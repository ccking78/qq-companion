"""Pinned follow-up routing update: existing credentials stay in the root profile."""
import argparse,importlib.util,json,os,sys,time,hashlib,datetime as dt
from pathlib import Path
spec=importlib.util.spec_from_file_location('cutover_helpers',Path(__file__).with_name('deepseek-cutover.py'))
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)

def diagnostics(cfg):
    folder=b.ROOT/'private/data/sessions'
    recent=[]
    if folder.is_dir():
        paths=sorted(folder.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:6]
        for path in paths:
            try:
                item=b.read(path)
                if not isinstance(item,dict):continue
                recent.append({'status':item.get('status'),'sentCount':len(item.get('sent',[])),
                    'modelRounds':item.get('rounds'),'hadActiveTopic':bool(item.get('activeTopic'))})
            except (ValueError,OSError,TypeError):pass
    print(json.dumps({'diagnostics':{'tier':cfg.get('store',{}).get('contextTier'),
        'randomPercent':cfg.get('store',{}).get('randomPercent'),
        'ttlMinutes':cfg.get('chatActive',{}).get('ttlMinutes'),'recentSessions':recent}}),flush=True)

def migrate(revision,source_dir):
    if b.os.geteuid()!=0 or not b.re.fullmatch('[a-f0-9]{40}',revision):raise RuntimeError('root_and_pinned_revision_required')
    source=Path(source_dir).resolve(strict=True)
    if not source.is_relative_to(b.ROOT/'releases') or source.name!='source':raise RuntimeError('verified_release_required')
    data=b.ROOT/'private/data';enablefile=data/'cloud-enablement.private.json';composefile=b.ROOT/'deploy/compose.yaml'
    if any(p.is_symlink() for p in (data/'config.json',enablefile,composefile)):raise RuntimeError('symlink_profile_refused')
    cfg=b.read(data/'config.json');enable=b.read(enablefile)
    if cfg.get('api',{}).get('baseUrl')!='https://api.deepseek.com' or cfg.get('api',{}).get('model')!='deepseek-flash' or cfg.get('companion',{}).get('enabled') is not True:raise RuntimeError('existing_deepseek_profile_required')
    if len(cfg.get('allow',{}).get('groups',[]))!=1 or cfg.get('allow',{}).get('private')!=[] or cfg.get('allowAllWhenEmpty') is not False:raise RuntimeError('single_group_profile_required')
    status=b.api(cfg,'status')
    if status.get('paused') or not status.get('onebot',{}).get('connected') or enable.get('enabled') is not True:raise RuntimeError('existing_agent_must_be_online')
    diagnostics(cfg);before={n:b.fingerprint(n) for n in b.PROTECTED};b.resources()
    candidate='qq-companion-agent:dialogue-'+revision[:12]
    print('1/4 构建续聊修复镜像。',flush=True)
    b.run(['docker','build','--memory=384m','--cpu-period=100000','--cpu-quota=50000','-f',str(source/'deploy/Dockerfile'),'-t',candidate,str(source)],timeout=1200,env=dict(os.environ,DOCKER_BUILDKIT='0'))
    print('2/4 在无外网隔离容器验证模拟群聊，不使用真实QQ或模型密钥。',flush=True)
    checks=b.run(['docker','run','--rm','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',
        '--memory=192m','--cpus=.50','--pids-limit=64','--tmpfs','/tmp:size=32m','-v',str(source/'test')+':/app/test:ro',
        candidate,'node','--max-old-space-size=128','/app/test/companion-dialogue-test.mjs'],timeout=180)
    print(checks.decode('utf-8',errors='replace'),flush=True)
    oldimage=b.run(['docker','inspect','--format','{{.Image}}','qq-companion-agent-1']).decode().strip()
    oldcompose=composefile.read_bytes();oldenable=enablefile.read_bytes()
    markerfile=data/'deepseek-deployment.json';oldmarker=markerfile.read_bytes()
    rollback=b.ROOT/'private'/('dialogue-rollback-'+revision[:12]);rollback.mkdir(mode=0o700,exist_ok=True)
    for name,blob in [('compose.yaml',oldcompose),('cloud-enablement.private.json',oldenable),('deepseek-deployment.json',oldmarker)]:
        dest=rollback/name;dest.write_bytes(blob);os.chmod(dest,0o600)
    b.write(rollback/'image.json',{'imageId':oldimage,'revision':revision})
    paused=False;swapped=False;deployed=False
    try:
        print('3/4 仅替换Agent，保持角色、密钥、预算与群范围。',flush=True)
        b.api(cfg,'pause',{'paused':True});paused=True
        for _ in range(35):
            if not b.api(cfg,'status').get('orchestrator',{}).get('running'):break
            time.sleep(1)
        swapped=True;b.compose('stop','agent')
        cfg=b.read(data/'config.json')
        b.write(enablefile,{**enable,'enabled':False},1000)
        composefile.write_text((source/'deploy/compose.yaml').read_text().replace('context: ..','context: '+str(source),1))
        b.run(['docker','tag',candidate,b.IMAGE]);b.compose('up','-d','--no-deps','--no-build','agent')
        ready=b.wait_ready(cfg)
        if ready.get('paused') is not True or ready.get('companion',{}).get('enabled') is not True:raise RuntimeError('policy_not_ready')
        if any(b.fingerprint(n)!=before[n] for n in b.PROTECTED):raise RuntimeError('protected_container_changed')
        b.write(enablefile,enable,1000);b.api(cfg,'pause',{'paused':False,'skipBacklog':True})
        final=b.api(cfg,'status')
        if final.get('paused') or not final.get('onebot',{}).get('connected'):raise RuntimeError('new_agent_not_online')
        marker=json.loads(oldmarker);marker.update(revision=revision,dialogueRoutingVerified=True,personaSha256=hashlib.sha256(cfg['persona']['roleText'].encode()).hexdigest())
        b.write(markerfile,marker,1000);deployed=True
        receipt={'ok':True,'revision':revision,'model':'deepseek-flash','dialogueRouting':True,'simulatedRegression':True,
            'onebotConnected':True,'paused':False,'protectedContainersUnchanged':True,'configUnchanged':b.read(data/'config.json')==cfg,
            'personaSha256':hashlib.sha256(cfg['persona']['roleText'].encode()).hexdigest(),'budget':final.get('companion'),'backup':'pending'}
        print('4/4 创建新备份并验证版本、角色与费用账本。',flush=True)
        since=dt.datetime.now(dt.timezone.utc)
        try:
            b.run(['systemd-run','--quiet','--wait','--collect','--unit=qq-dialogue-backup-'+revision[:12],'-p','Nice=19','-p','IOSchedulingClass=idle','-p','CPUQuota=20%','-p','MemoryHigh=128M','-p','MemoryMax=192M','/usr/bin/python3',str(b.ROOT/'deploy/backup-worker.py'),'--force'],timeout=1800)
            receipt['backupVerification']=b.verify_new_backup(revision,receipt['personaSha256'],since);receipt['backup']='forced_verified'
        except Exception:receipt['backup']='failed_needs_retry'
        b.write(b.ROOT/'private/companion-dialogue-receipt.json',receipt);print(json.dumps(receipt),flush=True)
    except BaseException:
        if swapped and not deployed:
            try:
                b.compose('stop','agent');enablefile.write_bytes(oldenable);os.chmod(enablefile,0o600);b.os.chown(enablefile,1000,1000)
                composefile.write_bytes(oldcompose);markerfile.write_bytes(oldmarker);os.chmod(markerfile,0o600);b.os.chown(markerfile,1000,1000)
                b.run(['docker','tag',oldimage,b.IMAGE]);b.compose('up','-d','--no-deps','--no-build','agent');b.wait_ready(cfg)
                b.api(cfg,'pause',{'paused':status['paused'],'skipBacklog':True});print('{"ok":false,"rolledBack":true}',flush=True)
            except BaseException:print(json.dumps({'ok':False,'rolledBack':False,'manualRecovery':str(rollback)}),flush=True)
        elif paused and not deployed:
            try:b.api(cfg,'pause',{'paused':status['paused'],'skipBacklog':True})
            except Exception:pass
        raise

def main(revision,source_dir):
    lock=(b.ROOT/'private/deepseek-cutover.lock').open('a')
    try:b.fcntl.flock(lock,b.fcntl.LOCK_EX|b.fcntl.LOCK_NB);migrate(revision,source_dir)
    finally:lock.close()

if __name__=='__main__':
    args=argparse.ArgumentParser();args.add_argument('--revision',required=True);args.add_argument('--source-dir',required=True);a=args.parse_args()
    try:main(a.revision,a.source_dir)
    except Exception as error:print(json.dumps({'ok':False,'error':type(error).__name__}));sys.exit(1)
