"""Root-only local backup worker. App snapshots are coherent; restic repositories are encrypted."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

ROOT = Path('/opt/qq-companion')
def parse_time(value):
    # Go emits nanoseconds; Python 3.10 accepts at most microseconds.
    return dt.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+', r'\1', value).replace('Z', '+00:00'))

def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default
def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix('.tmp')
    t.write_text(json.dumps(value, indent=2))
    os.chmod(t, 0o600)
    t.replace(p)
def safe_stage(root, name):
    if not re.fullmatch(r's_[a-f0-9]{24}', name):
        raise ValueError('Invalid stage id')
    p = root / name
    if p.is_symlink() or p.resolve().parent != root.resolve():
        raise ValueError('Invalid stage path')
    return p
def main(force=False):
    private = ROOT / 'private'
    repo, staging = private / 'backup-repo', private / 'backup-staging'
    control = private / 'backup-control'
    control.mkdir(mode=0o700, exist_ok=True)
    with (control / 'repository.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = load(control / 'state.json', {'purgedGeneration': 0, 'appliedGeneration': 0})
        status = private / 'data/backup-status.json'
        def report(error=None):
            save(control / 'state.json', state)
            save(status, {**state, 'checkedAt': dt.datetime.now(dt.timezone.utc).isoformat(), 'error': error})
            os.chown(status, 1000, 1000)
        env = dict(os.environ, RESTIC_REPOSITORY=str(repo),
                   RESTIC_PASSWORD_FILE=str(private / 'backup-password'),
                   GOMAXPROCS='1', GOMEMLIMIT='96MiB', RESTIC_CACHE_DIR=str(control / 'cache'))
        def restic(*args):
            p = subprocess.run(['/usr/local/bin/restic', *args], env=env,
                               capture_output=True, timeout=1800)
            if p.returncode:
                raise RuntimeError('restic_' + args[0] + '_failed')
            return p.stdout
        try:
            cfg = load(private / 'data/config.json', {})
            if not cfg.get('dataManagement', {}).get('enabled'):
                return
            if not (private / 'backup-password').is_file():
                raise RuntimeError('backup_password_missing')
            if not (repo / 'config').is_file():
                restic('init')
            lifecycle = load(private / 'data/data-management.json', {'generation': 0, 'onlineAppliedGeneration': 0, 'deletions': []})
            generation = lifecycle['generation']
            if lifecycle.get('onlineAppliedGeneration', 0) != generation:
                raise RuntimeError('online_deletion_pending')
            jobs = [d for d in lifecycle['deletions'] if d['generation'] > state.get('purgedGeneration', 0)]
            snapshots = json.loads(restic('snapshots', '--json'))
            if jobs:
                tags = {'chat_' + d['chatKey'].replace(':', '_') for d in jobs}
                # Untagged historical snapshots are included conservatively.
                ids = [s['id'] for s in snapshots
                       if not any(t.startswith('chat_') for t in s.get('tags', []))
                       or tags.intersection(s.get('tags', []))]
                for snapshot_id in ids:
                    restic('forget', snapshot_id)
                restic('prune', '--max-unused', '0')
                for p in staging.glob('s_*'):
                    shutil.rmtree(safe_stage(staging, p.name))
                cache = control / 'cache'
                if cache.exists():
                    if cache.is_symlink() or cache.resolve().parent != control.resolve():
                        raise ValueError('Invalid cache path')
                    shutil.rmtree(cache)
                state['purgedGeneration'] = generation
                report()
            # Retire expired snapshots independently of the daily backup schedule.
            cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)
            expired = [s['id'] for s in json.loads(restic('snapshots', '--json'))
                       if parse_time(s['time']) < cutoff]
            for snapshot_id in expired:
                restic('forget', snapshot_id)
            if expired:
                restic('prune', '--max-unused', '0')
            for old_stage in staging.glob('s_*'):
                shutil.rmtree(safe_stage(staging, old_stage.name))
            now = dt.datetime.now().astimezone()
            last = state.get('lastBackupAt')
            due = force or jobs or not last or (
                now.hour >= 4 and dt.datetime.fromisoformat(last).astimezone().date() < now.date())
            if not due:
                report()
                return
            if shutil.disk_usage(private).free < 1536 * 1024**2:
                raise RuntimeError('backup_low_disk_space')
            token = cfg.get('server', {}).get('token', '')
            if not token:
                raise RuntimeError('console_token_required')
            request = urllib.request.Request('http://127.0.0.1:19310/api/data-management/snapshot',
                data=b'{}', headers={'x-console-token': token, 'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(request, timeout=120) as response:
                snapshot = json.load(response)
            stage = safe_stage(staging, snapshot['id'])
            deployment = stage / 'deployment'
            deployment.mkdir()
            shutil.copy2(private / 'stack.env', deployment / 'stack.env')
            if (private / 'napcat').exists():
                shutil.copytree(private / 'napcat', deployment / 'napcat', symlinks=False)
            manifest = load(stage / 'snapshot-manifest.json', {})
            if manifest.get('generation') != generation:
                raise RuntimeError('generation_changed_before_backup')
            args = ['backup', str(stage), '--host', 'qq-companion', '--tag', 'qq-companion']
            for key in manifest.get('chats', []):
                if not re.fullmatch(r'(group|private):\d+', key):
                    raise ValueError('Invalid snapshot chat')
                args += ['--tag', 'chat_' + key.replace(':', '_')]
            try:
                restic(*args)
                # No stale snapshot may survive a deletion concurrent with this backup.
                if load(private / 'data/data-management.json', {}).get('generation', 0) != generation:
                    raise RuntimeError('generation_changed_during_backup')
                cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)
                for old in json.loads(restic('snapshots', '--json')):
                    if parse_time(old['time']) < cutoff:
                        restic('forget', old['id'])
                restic('prune', '--max-unused', '0')
                restic('check')
                state.update(lastBackupAt=dt.datetime.now(dt.timezone.utc).isoformat(),
                             appliedGeneration=generation, purgedGeneration=generation)
                report()
            finally:
                shutil.rmtree(safe_stage(staging, stage.name))
        except Exception as error:
            report(type(error).__name__ + ':' + str(error)[:120])
            raise

if __name__ == '__main__':
    import sys
    main('--force' in sys.argv)
