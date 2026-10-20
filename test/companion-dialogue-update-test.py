"""Offline update fault injection. No Docker, cloud access or real credentials."""
import contextlib,importlib.util,io,json,os,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
sys.modules.setdefault('fcntl',types.SimpleNamespace(LOCK_EX=1,LOCK_NB=2,flock=lambda *a:None))
spec=importlib.util.spec_from_file_location('dialogue_update',Path(__file__).resolve().parents[1]/'deploy/companion-dialogue-update.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);b=m.b;REV='b'*40
class Update(unittest.TestCase):
 def scenario(self,failure=None):
  with tempfile.TemporaryDirectory(prefix='qq-dialogue-update-') as td:
   root=Path(td);data=root/'private/data';data.mkdir(parents=True);(root/'deploy').mkdir();source=root/'releases/new/source';(source/'deploy').mkdir(parents=True)
   (source/'deploy/compose.yaml').write_text('context: ..')
   cfg={'api':{'baseUrl':'https://api.deepseek.com','model':'deepseek-flash','apiKey':'FAKE_ONLY'},'server':{'token':'FAKE'},'companion':{'enabled':True,'stopYuan':18},'allow':{'groups':['456'],'private':[]},'allowAllWhenEmpty':False,'persona':{'roleText':'equal peers'},'store':{'contextTier':3,'randomPercent':2},'chatActive':{'enabled':True,'ttlMinutes':3}}
   marker={'revision':'a'*40,'personaSha256':'old'}
   for name,item in [('config.json',cfg),('cloud-enablement.private.json',{'enabled':True}),('deepseek-deployment.json',marker)]:b.write(data/name,item)
   (root/'deploy/compose.yaml').write_text('old compose')
   calls=[];state={'paused':False};waits=[]
   def run(args,**kw):
    calls.append(args)
    if args[:2]==['docker','inspect']:return b'old-image'
    if args[:2]==['docker','build'] and failure=='build':raise RuntimeError('build failed')
    if args[:2]==['docker','run']:
     assert '--network=none' in args
     if failure=='probe':raise RuntimeError('probe failed')
     return b'PASS isolated dialogue'
    if args[0]=='systemd-run' and failure=='backup':raise RuntimeError('backup failed')
    return b''
   def compose(*args):
    calls.append(['compose',*args]);assert args[-1]=='agent'
    if args[0]=='stop' and failure=='stop' and calls.count(['compose','stop','agent'])==1:raise RuntimeError('partial stop')
   def api(cfg,endpoint,body=None):
    if endpoint=='pause':state['paused']=body['paused'];return {'ok':True}
    return {'paused':state['paused'],'onebot':{'connected':True},'orchestrator':{'running':[]},'companion':{'enabled':True}}
   def ready(cfg):
    waits.append(True)
    if failure=='ready' and len(waits)==1:raise RuntimeError('startup failed')
    state['paused']=True;return api(cfg,'status')
   with patch.object(b,'ROOT',root),patch.object(b.os,'geteuid',return_value=0,create=True),patch.object(b.os,'chown',create=True),patch.object(b,'resources'),patch.object(b,'fingerprint',return_value=('protected','start',0)),patch.object(b,'run',side_effect=run),patch.object(b,'compose',side_effect=compose),patch.object(b,'api',side_effect=api),patch.object(b,'wait_ready',side_effect=ready),patch.object(b,'verify_new_backup',side_effect=RuntimeError('readback mismatch') if failure=='backup_verify' else None,return_value={'snapshotId':'new'}),contextlib.redirect_stdout(io.StringIO()) as output:
    if failure in ('build','probe','stop','ready'):
     with self.assertRaises(RuntimeError):m.main(REV,str(source))
    else:m.main(REV,str(source))
   self.assertEqual(b.read(data/'config.json'),cfg,'existing API key and configuration must be untouched')
   self.assertFalse(state['paused'])
   if failure in ('build','probe'):
    self.assertFalse(any(x[0]=='compose' for x in calls));self.assertEqual(b.read(data/'deepseek-deployment.json'),marker)
   elif failure in ('stop','ready'):
    self.assertEqual((root/'deploy/compose.yaml').read_text(),'old compose');self.assertEqual(b.read(data/'deepseek-deployment.json'),marker);self.assertIn('"rolledBack":true',output.getvalue())
   else:
    receipt=b.read(root/'private/companion-dialogue-receipt.json')
    self.assertTrue(receipt['configUnchanged']);self.assertTrue(receipt['protectedContainersUnchanged'])
    self.assertEqual(receipt['backup'],'failed_needs_retry' if failure in ('backup','backup_verify') else 'forced_verified')
    self.assertEqual(b.read(data/'deepseek-deployment.json')['revision'],REV)
 def test_success(self):self.scenario()
 def test_build_failure(self):self.scenario('build')
 def test_probe_failure(self):self.scenario('probe')
 def test_partial_stop_rollback(self):self.scenario('stop')
 def test_startup_failure_rollback(self):self.scenario('ready')
 def test_backup_failure_keeps_online(self):self.scenario('backup')
 def test_readback_mismatch_keeps_online(self):self.scenario('backup_verify')
if __name__=='__main__':unittest.main()
