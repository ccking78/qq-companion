"""Root-only isolated Linux acceptance test for the production backup/deletion worker."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys
SOURCE=Path(__file__).resolve().parents[1]
TEMP=Path(os.environ['QQ_BACKUP_TEST_ROOT']).resolve()
TEMP.mkdir(parents=True,exist_ok=True)
base=Path(tempfile.mkdtemp(prefix='worker-fixture-',dir=TEMP)).resolve()
assert base.parent==TEMP
spec=importlib.util.spec_from_file_location('worker',SOURCE/'deploy/backup-worker.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
worker.ROOT=base
private=base/'private';data=private/'data';data.mkdir(parents=True)
(private/'backup-staging').mkdir()
(private/'backup-password').write_text('synthetic-test-only')
(private/'stack.env').write_text('TEST=1\n')
(data/'config.json').write_text(json.dumps({'dataManagement':{'enabled':True},'server':{'token':'fixture-only'}}))
state={'generation':0,'onlineAppliedGeneration':0,'deletions':[]}
env=dict(os.environ,RESTIC_REPOSITORY=str(private/'backup-repo'),RESTIC_PASSWORD_FILE=str(private/'backup-password'),GOMAXPROCS='1',GOMEMLIMIT='96MiB',RESTIC_CACHE_DIR=str(private/'verify-cache'))
def restic(*args):
    return subprocess.run(['/usr/local/bin/restic',*args],env=env,capture_output=True,check=True,timeout=120).stdout
@contextlib.contextmanager
def snapshot(*args,**kwargs):
    stageid='s_'+str(state['generation']).zfill(24)
    stage=private/'backup-staging'/stageid;stage.mkdir()
    (stage/'snapshot-manifest.json').write_text(json.dumps({'version':1,'generation':state['generation'],'chats':['group:123']}))
    (stage/'messages.json').write_text(json.dumps({'text':'synthetic-deleted-sentinel' if state['generation']==0 else 'synthetic-current'}))
    yield io.BytesIO(json.dumps({'id':stageid}).encode())
original=worker.urllib.request.urlopen
try:
    worker.urllib.request.urlopen=snapshot
    (data/'data-management.json').write_text(json.dumps(state))
    worker.main(force=True)
    old=json.loads(restic('snapshots','--json'))[0]['id']
    state.update(generation=1,onlineAppliedGeneration=1,deletions=[{'generation':1,'chatKey':'group:123','userId':'11111','at':1}])
    (data/'data-management.json').write_text(json.dumps(state))
    worker.main(force=True)
    snapshots=json.loads(restic('snapshots','--json'))
    assert snapshots and all(s['id']!=old for s in snapshots)
    status=json.loads((data/'backup-status.json').read_text())
    assert status['appliedGeneration']==status['purgedGeneration']==1 and status['error'] is None
    restic('check','--read-data')
    listing=[json.loads(row) for row in restic('ls','--json','latest').decode().splitlines()]
    messages=[item['path'] for item in listing if item.get('name')=='messages.json']
    assert len(messages)==1 and json.loads(restic('dump','latest',messages[0]))['text']=='synthetic-current'
    assert not list((private/'backup-staging').glob('s_*'))
    print(json.dumps({'ok':True,'linuxPythonCompatible':True,'workerDeletionAndRebackupVerified':True,'retiredSnapshotUnavailable':True,'encryptedDataVerified':True,'liveDataTouched':False}))
finally:
    worker.urllib.request.urlopen=original
    assert base.parent==TEMP and base.name.startswith('worker-fixture-')
    shutil.rmtree(base)
