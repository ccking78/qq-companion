"""Windows pull client. A forced SSH key cannot open a shell or forward ports."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import sys

# A pythonw parent does not hide consoles created by its SSH/restic children.
CHILD_OPTIONS = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
def parse_time(value):
    # Go emits nanoseconds; Python 3.10 accepts at most microseconds.
    return dt.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+', r'\1', value).replace('Z', '+00:00'))

def allowed(name):
    return name == 'config' or bool(re.fullmatch(r'(?:keys|snapshots|index)/[a-f0-9]+|data/[a-f0-9]{2}/[a-f0-9]+', name))
def sha(p):
    with p.open('rb') as file:
        h = hashlib.sha256()
        while b := file.read(262144):
            h.update(b)
        return h.hexdigest()
def line(stream):
    b = stream.readline(16 * 1024**2)
    if not b.endswith(b'\n'):
        raise ValueError('Protocol framing failed')
    return json.loads(b)
def send(stream, value):
    stream.write(json.dumps(value).encode() + b'\n')
    stream.flush()
def clean_legacy(cfg):
    for raw in cfg.get('legacyManagedPaths', []):
        old = Path(raw).resolve()
        scope = Path(cfg['legacyRoot']).resolve()
        if not old.is_relative_to(scope) or old == scope or Path(raw).is_symlink():
            raise ValueError('Legacy cleanup path escaped its registered scope')
        if old.is_dir():
            shutil.rmtree(old)
        elif old.is_file():
            old.unlink()

def expire_local(cfg, repo):
    # Run before networking: even if ECS is unreachable, online PCs retire old snapshots.
    if not (repo / 'config').is_file():
        return
    env = dict(os.environ, RESTIC_REPOSITORY=str(repo), RESTIC_PASSWORD_FILE=cfg['passwordFile'],
               RESTIC_CACHE_DIR=str(repo.parent / 'restic-cache'), GOMAXPROCS='1', GOMEMLIMIT='96MiB')
    snapshots = subprocess.run([cfg['restic'], 'snapshots', '--json'], env=env,
                               capture_output=True, check=True, timeout=300, **CHILD_OPTIONS)
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)
    retired = [s['id'] for s in json.loads(snapshots.stdout)
               if parse_time(s['time']) < cutoff]
    for snapshot in retired:
        subprocess.run([cfg['restic'], 'forget', snapshot], env=env, capture_output=True, check=True, timeout=300, **CHILD_OPTIONS)
    if retired:
        subprocess.run([cfg['restic'], 'prune', '--max-unused', '0'], env=env,
                       capture_output=True, check=True, timeout=1800, **CHILD_OPTIONS)
        cache = repo.parent / 'restic-cache'
        if cache.exists():
            if cache.is_symlink() or cache.resolve().parent != repo.parent:
                raise ValueError('Cache path escaped scope')
            shutil.rmtree(cache)

def sync(config_path):
    cfg = json.loads(Path(config_path).read_text(encoding='utf-8-sig'))
    repo = Path(cfg['repository']).resolve()
    # Scope is explicit. No computed deletion is allowed outside this directory.
    repo.mkdir(parents=True, exist_ok=True)
    marker = repo.parent / 'sync-incomplete'
    marker.write_text(dt.datetime.now(dt.timezone.utc).isoformat())
    deadline = cfg.get('legacyExpiresAt')
    if deadline and dt.datetime.now(dt.timezone.utc) >= parse_time(deadline):
        clean_legacy(cfg)
    expire_local(cfg, repo)
    args = [cfg['ssh'], '-T', '-i', cfg['identityFile'], '-o', 'BatchMode=yes',
            '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'UserKnownHostsFile=' + cfg['knownHosts'], '-o', 'GlobalKnownHostsFile=none',
            '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3', cfg['user'] + '@' + cfg['host']]
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **CHILD_OPTIONS)
    try:
        manifest = line(p.stdout)
        if manifest.get('ok') is not True:
            raise RuntimeError(manifest.get('error', 'No manifest'))
        files = manifest['files']
        if not isinstance(files, dict) or any(not allowed(name) for name in files):
            raise ValueError('Unsafe manifest')
        ledger = repo.parent / 'deletion-ledger.json'
        prior = json.loads(ledger.read_text()) if ledger.exists() else {'generation': -1}
        if manifest['generation'] < prior['generation']:
            raise RuntimeError('Server deletion ledger is older than local ledger')
        if manifest['generation'] > prior['generation'] and manifest.get('deletions'):
            clean_legacy(cfg)
            cache = repo.parent / 'restic-cache'
            if cache.exists():
                if cache.is_symlink() or cache.resolve().parent != repo.parent:
                    raise ValueError('Cache path escaped scope')
                shutil.rmtree(cache)
        # Retired repository files and interrupted downloads are removed first.
        for old in repo.rglob('*'):
            if old.is_symlink():
                raise ValueError('Local repository symlink')
            if old.is_file() and old.relative_to(repo).as_posix() not in files:
                old.unlink()
        wanted = []
        for name, meta in files.items():
            dest = repo / name
            if not dest.resolve().is_relative_to(repo):
                raise ValueError('Local path escape')
            if not dest.is_file() or dest.stat().st_size != meta['size'] or sha(dest) != meta['sha256']:
                wanted.append(name)
        send(p.stdin, {'files': wanted})
        for name in wanted:
            header = line(p.stdout)
            if header.get('file') != name or header.get('sha256') != files[name]['sha256'] or header.get('size') != files[name]['size']:
                raise ValueError('File header mismatch')
            dest = repo / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            temp = dest.with_name(dest.name + '.partial')
            remaining = header['size']
            h = hashlib.sha256()
            with temp.open('wb') as out:
                while remaining:
                    b = p.stdout.read(min(262144, remaining))
                    if not b:
                        raise EOFError('Interrupted backup download')
                    remaining -= len(b)
                    h.update(b)
                    out.write(b)
            if h.hexdigest() != header['sha256']:
                temp.unlink()
                raise ValueError('Backup checksum mismatch')
            temp.replace(dest)
        complete = line(p.stdout)
        if complete.get('ok') is not True or complete.get('generation') != manifest['generation']:
            raise RuntimeError('Deletion generation changed; retry sync')
        env = dict(os.environ, RESTIC_REPOSITORY=str(repo), RESTIC_PASSWORD_FILE=cfg['passwordFile'],
                   RESTIC_CACHE_DIR=str(repo.parent / 'restic-cache'), GOMAXPROCS='1')
        check = subprocess.run([cfg['restic'], 'check'], env=env, capture_output=True, timeout=300, **CHILD_OPTIONS)
        if check.returncode:
            raise RuntimeError('Local repository verification failed')
        # Record deletion ledger separately; restores must never replace it with an old snapshot.
        ledger.write_text(json.dumps({'generation': manifest['generation'], 'deletions': manifest.get('deletions', [])}, indent=2))
        send(p.stdin, {'generation': manifest['generation'], 'verified': True})
        if line(p.stdout).get('acknowledged') is not True:
            raise RuntimeError('Acknowledgement rejected')
        p.stdin.close()
        p.wait(timeout=15)
        if p.returncode:
            raise RuntimeError('Backup channel failed')
        marker.unlink(missing_ok=True)
        print(json.dumps({'ok': True, 'generation': manifest['generation'], 'downloaded': len(wanted)}))
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=10)
if __name__ == '__main__':
    config = Path(sys.argv[1])
    # Windows Task Scheduler skips overlap too; this also covers manual invocations.
    with (config.parent / 'sync-client.lock').open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sync(config)
