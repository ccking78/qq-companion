"""Offline fault injection for the root migration; no Docker, network or real credentials."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.modules.setdefault('fcntl', types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a:None))
spec=importlib.util.spec_from_file_location('cutover',Path(__file__).resolve().parents[1]/'deploy/deepseek-cutover.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
REV='a'*40
class Migration(unittest.TestCase):
    def scenario(self, failure=None):
        with tempfile.TemporaryDirectory(prefix='qq-cutover-') as temp:
            root=Path(temp); data=root/'private/data'; data.mkdir(parents=True); (root/'deploy').mkdir()
            old={'api':{'baseUrl':'http://old.local','apiKey':'OLD_PRIVATE','model':'old'},
                 'allow':{'groups':['123'],'private':[]},'allowAllWhenEmpty':False,'server':{'token':'PRIVATE_CONSOLE'},
                 'dataManagement':{'enabled':True,'chatDays':30},'skills':{'owner-identity':{'enabled':True}},
                 'personaByChat':{'123':{'roleText':'old master'}}}
            (data/'config.json').write_text(json.dumps(old)); enable={'version':1,'enabled':True,'groups':['123']}
            (data/'cloud-enablement.private.json').write_text(json.dumps(enable));(root/'private/stack.env').write_text('')
            oldcompose='old compose';(root/'deploy/compose.yaml').write_text(oldcompose)
            calls=[]; states={'paused':False}; switched={'value':False}; waits={'count':0}
            def fake_source(revision, source):
                assert revision==REV
                (source/'deploy').mkdir(parents=True)
                (source/'deploy/persona.example.json').write_text(json.dumps({'persona':{'roleText':'equal peers','customRules':'equal','systemPromptOverride':''}}))
                (source/'deploy/compose.yaml').write_text('context: ..')
                (source/'deploy/deepseek-acceptance.mjs').write_text('')
            def fake_run(args,**kw):
                calls.append(args)
                if args[:2]==['docker','inspect']: return b'sha256:oldimage'
                if args[:2]==['docker','run']:
                    probe=next((root/'releases').iterdir())/'probe'
                    m.write(probe/'companion-policy.json',{'version':1,'months':{'2026-10':.01},'day':'','topics':0,'attempts':0,'lastAttempt':0})
                    if failure=='acceptance': raise RuntimeError('synthetic_api_failure')
                    return b'{"ok":true}'
                if args[0]=='systemd-run' and failure=='backup': raise RuntimeError('synthetic_backup_failure')
                return b''
            def fake_compose(*args):
                calls.append(['compose',*args])
                assert args[-1]=='agent', 'only agent may be mutated'
                if args[0]=='up': switched['value']=True
            def fake_api(cfg,endpoint,body=None):
                if endpoint=='pause': states['paused']=body['paused'];return {'ok':True}
                return {'paused':states['paused'],'onebot':{'connected':True},'orchestrator':{'running':[]},'companion':{'enabled':True}}
            def fake_ready(cfg):
                waits['count']+=1
                if failure=='ready' and waits['count']==1: raise RuntimeError('synthetic_startup_failure')
                states['paused']=True
                return fake_api(cfg,'status')
            with patch.object(m,'ROOT',root),patch.object(m.os,'geteuid',return_value=0,create=True),patch.object(m.os,'chown',create=True),patch.object(m,'resources'),patch.object(m,'secret_key',return_value='sk-TEST_ONLY_123456789'),patch.object(m,'fingerprint',return_value=('id','started',0)),patch.object(m,'fetch_source',side_effect=fake_source),patch.object(m,'run',side_effect=fake_run),patch.object(m,'compose',side_effect=fake_compose),patch.object(m,'api',side_effect=fake_api),patch.object(m,'wait_ready',side_effect=fake_ready),contextlib.redirect_stdout(io.StringIO()) as output:
                if failure in ('acceptance','ready'):
                    with self.assertRaises(RuntimeError):m.main(REV)
                else:m.main(REV)
            current=m.read(data/'config.json')
            assert not list((root/'releases').glob('*/probe/config.json')), 'temporary key must be cleaned'
            assert m.read(data/'companion-policy.json')['months']['2026-10']==.01, 'paid preflight retained'
            assert 'sk-TEST_ONLY' not in output.getvalue() and 'OLD_PRIVATE' not in output.getvalue()
            if failure in ('acceptance','ready'):
                self.assertEqual(current,old)
                self.assertEqual((root/'deploy/compose.yaml').read_text(),oldcompose)
                self.assertFalse(states['paused'])
                if failure=='acceptance':self.assertFalse(switched['value'])
                else:self.assertIn('"rolledBack": true',output.getvalue())
            else:
                self.assertEqual(current['api']['baseUrl'],'https://api.deepseek.com')
                self.assertEqual(current['api']['provider'],'');self.assertEqual(current['memory']['useChatModel'],True)
                self.assertEqual(current['personaByChat'],{});self.assertFalse(current['skills']['owner-identity']['enabled'])
                self.assertEqual(current['dataManagement'],old['dataManagement']);self.assertEqual(current['allow'],old['allow'])
                self.assertEqual(m.read(data/'cloud-enablement.private.json'),enable)
                self.assertEqual(m.read(root/'private/deepseek-cutover-receipt.json')['backup'],'failed_needs_retry' if failure=='backup' else 'forced_success')
    def test_success(self):self.scenario()
    def test_api_failure_preserves_old_online(self):self.scenario('acceptance')
    def test_start_failure_restores_config_and_image(self):self.scenario('ready')
    def test_backup_failure_keeps_working_new_agent(self):self.scenario('backup')
if __name__=='__main__':unittest.main()
