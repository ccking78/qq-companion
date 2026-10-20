"""Forced SSH command: serve ONLY encrypted backup files, then accept a generation acknowledgement."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sys
ROOT = Path('/opt/qq-companion/private')
REPO = ROOT / 'backup-repo'
def load(path, fallback):
    return json.loads(path.read_text()) if path.exists() else fallback
def send(obj):
    sys.stdout.buffer.write(json.dumps(obj, separators=(',', ':')).encode() + b'\n')
    sys.stdout.buffer.flush()
def receive():
    line = sys.stdin.buffer.readline(1048576)
    if not line.endswith(b'\n'):
        raise ValueError('Oversized request')
    return json.loads(line)
def allowed(name):
    return name == 'config' or bool(re.fullmatch(r'(?:keys|snapshots|index)/[a-f0-9]+|data/[a-f0-9]{2}/[a-f0-9]+', name))
def digest(p):
    with p.open('rb') as file:
        h = hashlib.sha256()
        while block := file.read(262144):
            h.update(block)
        return h.hexdigest()
def main():
    signal.alarm(600)
    with (ROOT / 'backup-control/repository.lock').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        state = load(ROOT / 'data/data-management.json', {'generation': 0, 'deletions': []})
        control = load(ROOT / 'backup-control/state.json', {})
        generation = state['generation']
        if control.get('purgedGeneration', -1) < generation:
            send({'ok': False, 'error': 'backup_deletion_pending', 'generation': generation})
            return
        files = {}
        for p in REPO.rglob('*'):
            if p.is_symlink():
                raise ValueError('Repository symlink')
            if not p.is_file():
                continue
            name = p.relative_to(REPO).as_posix()
            if allowed(name):
                files[name] = {'size': p.stat().st_size, 'sha256': digest(p)}
        send({'ok': True, 'generation': generation, 'files': files, 'deletions': state['deletions']})
        request = receive()
        wanted = request.get('files', [])
        if not isinstance(wanted, list) or len(wanted) > len(files) or len(wanted) != len(set(wanted)):
            raise ValueError('Invalid file list')
        for name in wanted:
            if name not in files or not allowed(name):
                raise ValueError('Invalid repository file')
            p = REPO / name
            if p.resolve().is_relative_to(REPO.resolve()) is False or p.is_symlink():
                raise ValueError('Path escape')
            send({'file': name, **files[name]})
            with p.open('rb') as file:
                while block := file.read(262144):
                    sys.stdout.buffer.write(block)
            sys.stdout.buffer.flush()
        if load(ROOT / 'data/data-management.json', {}).get('generation', 0) != generation:
            send({'ok': False, 'error': 'generation_changed'})
            return
        send({'ok': True, 'complete': True, 'generation': generation})
        ack = receive()
        if ack.get('generation') != generation or ack.get('verified') is not True:
            raise ValueError('Invalid acknowledgement')
        if load(ROOT / 'data/data-management.json', {}).get('generation', 0) != generation:
            send({'ok': False, 'error': 'generation_changed'})
            return
        target = ROOT / 'data/backup-sync-ack.json'
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps({'generation': generation, 'at': datetime.datetime.now(datetime.timezone.utc).isoformat()}))
        temporary.chmod(0o600)
        temporary.replace(target)
        os.chown(target, 1000, 1000)
        send({'ok': True, 'acknowledged': True})
if __name__ == '__main__':
    main()
