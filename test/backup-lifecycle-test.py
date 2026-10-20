"""Real encrypted repository -> restricted-channel client -> verified isolated restore."""
import contextlib
import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[1]
TMP = Path(os.environ.get('QQ_TEST_TEMP_ROOT', tempfile.gettempdir()))
TMP.mkdir(parents=True, exist_ok=True)
base = Path(tempfile.mkdtemp(prefix='qq-backup-test-', dir=TMP)).resolve()
RESTIC = os.environ.get('RESTIC_TEST_BIN', shutil.which('restic') or 'restic')
def module(name, file):
    spec=importlib.util.spec_from_file_location(name, file)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
syncmod=module('sync_backup', ROOT/'deploy/sync-backup.py')
restoremod=module('restore_backup', ROOT/'deploy/restore-backup.py')
assert syncmod.parse_time('2026-10-20T12:12:38.716583916+08:00').microsecond==716583
class Fake:
    def __init__(self, payload):
        self.stdout=io.BytesIO(payload);self.stdin=io.BytesIO();self.stderr=io.BytesIO();self.returncode=0
    def poll(self):return 0
    def wait(self, **kwargs):return 0
real_popen=subprocess.Popen
try:
    repo=base/'source-repo';target=base/'local/repository';target.parent.mkdir(parents=True)
    password=base/'password';password.write_text('isolated-test-password')
    data=base/'snapshot';data.mkdir()
    env=dict(os.environ,RESTIC_REPOSITORY=str(repo),RESTIC_PASSWORD_FILE=str(password),
             RESTIC_CACHE_DIR=str(base/'source-cache'),GOMAXPROCS='1')
    def run(*args):
        p=subprocess.run([RESTIC,*args],env=env,capture_output=True,check=True)
        return p.stdout
    run('init')
    (data/'snapshot-manifest.json').write_text(json.dumps({'version':1,'generation':0}))
    (data/'messages.json').write_text(json.dumps({'text':'deleted-sensitive-sentinel'}))
    run('backup',str(data),'--host','qq-companion','--time',(datetime.datetime.now()-datetime.timedelta(days=8)).strftime('%Y-%m-%d %H:%M:%S'))
    first=json.loads(run('snapshots','--json'))[0]['id']
    shutil.copytree(repo,target)
    (data/'messages.json').write_text(json.dumps({'text':'keep-current-data'}))
    (data/'snapshot-manifest.json').write_text(json.dumps({'version':1,'generation':1}))
    run('backup',str(data),'--host','qq-companion')
    run('forget',first);run('prune','--max-unused','0')
    files={}
    for p in repo.rglob('*'):
        if p.is_file() and syncmod.allowed(p.relative_to(repo).as_posix()):
            name=p.relative_to(repo).as_posix()
            files[name]={'size':p.stat().st_size,'sha256':syncmod.sha(p)}
    wanted=[name for name,m in files.items() if not (target/name).exists() or syncmod.sha(target/name)!=m['sha256']]
    def encode(obj):return json.dumps(obj).encode()+b'\n'
    payload=encode({'ok':True,'generation':1,'files':files,'deletions':[{'generation':1,'chatKey':'group:123','userId':'11111','at':1}]})
    for name in wanted:
        payload+=encode({'file':name,**files[name]})+(repo/name).read_bytes()
    payload+=encode({'ok':True,'complete':True,'generation':1})+encode({'ok':True,'acknowledged':True})
    cfg={'ssh':'fake-ssh','identityFile':'none','knownHosts':'none','user':'root','host':'test',
         'repository':str(target),'passwordFile':str(password),'restic':RESTIC}
    config=base/'config.json';config.write_text(json.dumps(cfg))
    expired=base/'expired-repo'
    shutil.copytree(target,expired)
    syncmod.expire_local(cfg,expired)
    assert len(json.loads(subprocess.run([RESTIC,'snapshots','--json'],env=dict(env,RESTIC_REPOSITORY=str(expired)),capture_output=True,check=True).stdout))==0
    subprocess.Popen=lambda args,*a,**kw: Fake(payload) if args[0]=='fake-ssh' else real_popen(args,*a,**kw)
    syncmod.sync(config)
    subprocess.Popen=real_popen
    receipt=restoremod.restore(config,base/'restored')
    restored=Path(receipt['stagingDataDirectory'])
    assert json.loads((restored/'messages.json').read_text())['text']=='keep-current-data'
    assert receipt['generation']==1 and receipt['appliedToLive'] is False
    actual={p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file() and syncmod.allowed(p.relative_to(target).as_posix())}
    assert actual==set(files)
    # Refuse both rollback of a deletion ledger and a path-traversal manifest.
    for bad in [
      {'ok':True,'generation':0,'files':files},
      {'ok':True,'generation':2,'files':{'../escape':{'size':1,'sha256':'x'}}}
    ]:
        subprocess.Popen=lambda args,*a,**kw: Fake(encode(bad)) if args[0]=='fake-ssh' else real_popen(args,*a,**kw)
        try:syncmod.sync(config)
        except (RuntimeError,ValueError):pass
        else:raise AssertionError('Unsafe manifest accepted')
        subprocess.Popen=real_popen
    try:restoremod.restore(config,base/'blocked')
    except RuntimeError:pass
    else:raise AssertionError('Incomplete repository restored')
    print('PASS: real restic encryption, retired snapshot pruning, verified sync, isolated restore, path rejection, ledger rollback rejection, incomplete-restore rejection.')
finally:
    subprocess.Popen=real_popen
    assert base.parent==TMP.resolve() and base.name.startswith('qq-backup-test-')
    shutil.rmtree(base)
