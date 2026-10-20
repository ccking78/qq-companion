"""Restore to a NEW staging directory, verify every file, and reject pre-deletion snapshots."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
def restore(config_path, target_path, snapshot='latest'):
    cfg = json.loads(Path(config_path).read_text(encoding='utf-8-sig'))
    repo = Path(cfg['repository']).resolve()
    if (repo.parent / 'sync-incomplete').exists():
        raise RuntimeError('Backup synchronization is incomplete; do not restore')
    target = Path(target_path).resolve()
    if target.exists() or target == repo or target.is_relative_to(repo) or repo.is_relative_to(target):
        raise ValueError('Restore target must be a new directory outside the repository')
    env = dict(os.environ, RESTIC_REPOSITORY=str(repo), RESTIC_PASSWORD_FILE=cfg['passwordFile'],
               RESTIC_CACHE_DIR=str(repo.parent / 'restic-cache'), GOMAXPROCS='1')
    ledger_file = repo.parent / 'deletion-ledger.json'
    ledger = json.loads(ledger_file.read_text()) if ledger_file.exists() else {'generation': 0}
    # Verify snapshot generation before extracting any plaintext.
    paths = subprocess.run([cfg['restic'], 'ls', '--json', snapshot],
                           env=env, capture_output=True, check=True).stdout.decode()
    manifests = [json.loads(row)['path'] for row in paths.splitlines()
                 if row.startswith('{') and json.loads(row).get('name') == 'snapshot-manifest.json']
    if len(manifests) != 1:
        raise RuntimeError('Snapshot manifest missing or ambiguous')
    raw = subprocess.run([cfg['restic'], 'dump', snapshot, manifests[0]],
                         env=env, capture_output=True, check=True).stdout
    manifest = json.loads(raw)
    if manifest.get('generation', -1) < ledger['generation']:
        raise RuntimeError('Snapshot predates a deletion; restore rejected')
    target.mkdir(parents=True)
    subprocess.run([cfg['restic'], 'restore', snapshot, '--target', str(target), '--verify'],
                   env=env, capture_output=True, check=True, timeout=1800)
    restored = list(target.rglob('snapshot-manifest.json'))
    if len(restored) != 1:
        raise RuntimeError('Restored manifest missing or ambiguous')
    data = restored[0].parent
    count = 0
    for p in data.rglob('*'):
        if p.is_symlink():
            raise RuntimeError('Symlink in restored data')
        if p.is_file():
            if p.suffix == '.json':
                json.loads(p.read_text(encoding='utf-8-sig'))
            count += 1
    receipt = {'ok': True, 'generation': manifest['generation'], 'files': count,
               'stagingDataDirectory': str(data), 'appliedToLive': False}
    (target / 'restore-receipt.json').write_text(json.dumps(receipt, indent=2))
    return receipt
if __name__ == '__main__':
    print(json.dumps(restore(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 'latest')))
