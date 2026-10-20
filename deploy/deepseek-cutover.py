"""One-time root console migration. Secrets enter through /dev/tty, never argv or stdout."""
import argparse
import fcntl
import getpass
import hashlib
import datetime as dt
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import urllib.request
import zlib

ROOT = Path('/opt/qq-companion')
PROTECTED = ['qq-companion-napcat-1', 'kewang-backend-1']
IMAGE = 'qq-companion-agent:cloud'

def run(args, *, timeout=600, env=None):
    r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env)
    if r.returncode:
        raise RuntimeError('command_failed:' + args[0])
    return r.stdout

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def write(p, obj, uid=None):
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    t = p.with_name(p.name + '.tmp')
    t.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    os.chmod(t, 0o600)
    if uid is not None: os.chown(t, uid, uid)
    t.replace(p)

def fingerprint(name):
    item = json.loads(run(['docker', 'inspect', name]))[0]
    if not item['State']['Running']: raise RuntimeError('protected_container_not_running')
    return (item['Id'], item['State']['StartedAt'], item['RestartCount'])

def api(cfg, endpoint, body=None):
    req = urllib.request.Request('http://127.0.0.1:19310/api/' + endpoint,
        headers={'x-console-token': cfg['server']['token'], 'content-type': 'application/json'},
        data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=8) as res: return json.load(res)

def compose(*args):
    return run(['docker', 'compose', '--project-name', 'qq-companion', '--env-file',
        str(ROOT / 'private/stack.env'), '-f', str(ROOT / 'deploy/compose.yaml'), *args])

def wait_ready(cfg):
    for _ in range(45):
        try:
            s = api(cfg, 'status')
            if s.get('onebot', {}).get('connected'): return s
        except Exception: pass
        time.sleep(2)
    raise RuntimeError('agent_onebot_not_ready')

def fetch_source(revision, dest):
    url = 'https://codeload.github.com/ccking78/qq-companion/tar.gz/' + revision
    with urllib.request.urlopen(url, timeout=60) as response:
        blob = response.read(64 * 1024**2 + 1)
    if len(blob) > 64 * 1024**2: raise RuntimeError('source_archive_too_large')
    with tarfile.open(fileobj=io.BytesIO(blob), mode='r:gz') as archive:
        total = 0
        for entry in archive.getmembers():
            parts = Path(entry.name).parts[1:]
            if not parts: continue
            if any(x in ('..', '') for x in parts) or Path(*parts).is_absolute(): raise RuntimeError('archive_path')
            if not entry.isdir() and not entry.isfile(): raise RuntimeError('archive_type')
            total += entry.size
            if total > 256 * 1024**2: raise RuntimeError('expanded_archive_too_large')
            target = dest.joinpath(*parts)
            if entry.isdir(): target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(entry) as src, target.open('wb') as out: shutil.copyfileobj(src, out)

def patch_config(old, persona, key):
    cfg = json.loads(json.dumps(old))
    cfg.setdefault('api', {}).update(baseUrl='https://api.deepseek.com', apiKey=key,
        model='deepseek-flash', provider='', fallbackModels=[], visionModel='deepseek-flash',
        videoModel='', vision=True, video=False, videoMode='off', thinkingMode='off',
        thinkingEffort='off', thinkingBudget=0, maxRounds=4, timeoutMs=60000,
        useOfficialPrice=False, priceInputPerM=2, priceOutputPerM=8, priceCachedPerM=.04,
        modelPrices={'deepseek-flash': {'in': 2, 'out': 8, 'cached': .04}})
    cfg.update(companion={'enabled': True, 'stopYuan': 18}, sessionRetryAttempts=0,
        maxConcurrentRuns=1, personaUnified=True, personaByChat={})
    cfg.setdefault('persona', {}).update(persona)
    cfg['persona'].update(botName='小鲸鱼', selfNickname='小鲸鱼', participation='medium')
    cfg.setdefault('store', {}).update(contextSliderPos=21.4, contextTier=3, randomPercent=2,
        unifiedTier=True, groupSliderPos={}, historyCount=24, peakSchedule={'enabled':False},
        keywords=['小鲸鱼', '大肥鱼', '肥鱼', '胖鱼', '大骚鱼'])
    cfg['chatActive'] = {'enabled':True, 'ttlMinutes':3}
    cfg['proactive'] = {'enabled':True, 'checkIntervalMinMs':3600000,
        'checkIntervalMaxMs':7200000, 'idleThresholdMs':3600000, 'probability':.25}
    cfg.setdefault('memory', {}).update(useChatModel=True)
    cfg.setdefault('tools', {}).update(crossChatSend=False)
    cfg['tools'].setdefault('overrides', {})['send_to'] = False
    cfg.setdefault('webSearch', {}).update(provider='bing', searchUrl='https://cn.bing.com/search')
    cfg.setdefault('extensions', {})['hotReload'] = False
    for skill in cfg.get('skills', {}).values():
        if isinstance(skill, dict): skill['enabled'] = False
    return cfg

def png():
    def chunk(kind, data): return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))
    row = b'\x00' + bytes([255,0,0])*32 + bytes([0,0,255])*32
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB',64,64,8,2,0,0,0)) + chunk(b'IDAT',zlib.compress(row*64)) + chunk(b'IEND',b'')

def secret_key(key_file=None):
    if key_file:
        key_path=Path(key_file)
        stat=key_path.stat()
        if key_path.is_symlink() or stat.st_uid != 0 or stat.st_mode & 0o077:
            raise RuntimeError('root_only_key_file_required')
        value=key_path.read_text().strip()
        key_path.unlink()
        return value
    with open('/dev/tty','r+') as tty:
        return getpass.getpass('DeepSeek API Key: ', stream=tty).strip()

def resources():
    if shutil.disk_usage(ROOT).free < 3 * 1024**3: raise RuntimeError('need_3GiB_free_disk')
    mem = dict(line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())
    if int(mem['MemAvailable'].split()[0]) < 300*1024: raise RuntimeError('need_300MiB_available_memory')

def verify_new_backup(revision, role_sha, since):
    private=ROOT/'private'
    env=dict(os.environ,RESTIC_REPOSITORY=str(private/'backup-repo'),
        RESTIC_PASSWORD_FILE=str(private/'backup-password'),GOMAXPROCS='1',GOMEMLIMIT='96MiB',
        RESTIC_CACHE_DIR=str(private/'backup-control/cache'))
    def restic(*args): return run(['/usr/local/bin/restic',*args],env=env,timeout=180)
    def timestamp(value):
        return dt.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+',r'\1',value).replace('Z','+00:00'))
    snapshots=json.loads(restic('snapshots','--json'))
    recent=[x for x in snapshots if x.get('hostname')=='qq-companion' and timestamp(x['time'])>=since]
    if not recent: raise RuntimeError('new_backup_snapshot_missing')
    latest=max(recent,key=lambda x:timestamp(x['time']))
    if len(latest.get('paths',[]))!=1:raise RuntimeError('unexpected_backup_paths')
    base=latest['paths'][0].rstrip('/')
    def dump(name):return json.loads(restic('dump',latest['id'],base+'/'+name))
    marker=dump('deepseek-deployment.json');config=dump('config.json');journal=dump('companion-policy.json')
    role_hash=hashlib.sha256(config.get('persona',{}).get('roleText','').encode()).hexdigest()
    if marker.get('revision')!=revision or marker.get('personaSha256')!=role_sha or role_hash!=role_sha:
        raise RuntimeError('backup_deployment_marker_mismatch')
    if config.get('api',{}).get('model')!='deepseek-flash' or config.get('api',{}).get('baseUrl')!='https://api.deepseek.com':
        raise RuntimeError('backup_model_config_mismatch')
    if journal.get('version')!=1 or not isinstance(journal.get('months'),dict):
        raise RuntimeError('backup_policy_journal_missing')
    return {'snapshotId':latest['id'],'time':latest['time'],'configVerified':True,
        'personaVerified':True,'policyJournalVerified':True,'revisionVerified':True}

def main(revision, source_dir=None, key_file=None):
    if os.geteuid() != 0 or not re.fullmatch('[0-9a-f]{40}', revision): raise RuntimeError('root_and_pinned_revision_required')
    lock = (ROOT / 'private/deepseek-cutover.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return migrate(revision, source_dir, key_file)
    finally:
        lock.close()

def migrate(revision, source_dir=None, key_file=None):
    cfgfile = ROOT / 'private/data/config.json'
    enablefile = ROOT / 'private/data/cloud-enablement.private.json'
    composefile = ROOT / 'deploy/compose.yaml'
    old = read(cfgfile); enabled = read(enablefile)
    if cfgfile.is_symlink() or enablefile.is_symlink() or composefile.is_symlink(): raise RuntimeError('symlink_profile_refused')
    before = {n:fingerprint(n) for n in PROTECTED}
    if enabled.get('enabled') is not True or len(old.get('allow', {}).get('groups', [])) != 1 or old.get('allow', {}).get('private') != [] or old.get('allowAllWhenEmpty') is not False:
        raise RuntimeError('single_group_profile_required')
    if old.get('companion', {}).get('enabled'):
        raise RuntimeError('already_migrated_check_status_instead_of_rerunning')
    status = api(old, 'status')
    if status.get('paused') or not status.get('onebot', {}).get('connected'): raise RuntimeError('existing_agent_must_be_online')
    resources()
    if source_dir:
        source=Path(source_dir).resolve(strict=True)
        if not source.is_relative_to(ROOT/'releases') or source.name != 'source':
            raise RuntimeError('source_must_be_verified_release_directory')
        release=source.parent
    else:
        release=ROOT/'releases'/('deepseek-'+revision+'-'+str(time.time_ns()))
        source=release/'source'
        release.mkdir(parents=True,mode=0o700)
        fetch_source(revision,source)
    print('1/5 从固定版本发布包构建受限 Agent 镜像。',flush=True)
    candidate = 'qq-companion-agent:deepseek-' + revision[:12]
    run(['docker','build','--memory=384m','--cpu-period=100000','--cpu-quota=50000',
        '-f',str(source/'deploy/Dockerfile'),'-t',candidate,str(source)],
        timeout=1200, env=dict(os.environ, DOCKER_BUILDKIT='0'))
    print('2/5 输入 DeepSeek 密钥；输入内容不会显示或回传。', flush=True)
    key = secret_key(key_file)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{16,256}', key): raise RuntimeError('invalid_key_format')
    persona = read(source / 'deploy/persona.example.json')['persona']
    cfg = patch_config(old, persona, key); key = None
    probe = release / 'probe'; probe.mkdir(mode=0o700); os.chown(probe,1000,1000)
    # Parent traversal is needed by the rootless acceptance container's bind mount only.
    journal = ROOT / 'private/data/companion-policy.json'
    if journal.exists(): shutil.copy2(journal,probe/journal.name); os.chown(probe/journal.name,1000,1000)
    (probe/'probe.png').write_bytes(png())
    oldimage = run(['docker','inspect','--format','{{.Image}}','qq-companion-agent-1']).decode().strip()
    oldcompose = composefile.read_bytes(); oldconfig = cfgfile.read_bytes(); oldenable = enablefile.read_bytes()
    rollback = ROOT / 'private/deepseek-rollback'; rollback.mkdir(mode=0o700,exist_ok=True)
    for name,blob in [('config.json',oldconfig),('cloud-enablement.private.json',oldenable),('compose.yaml',oldcompose)]:
        dest=rollback/name; dest.write_bytes(blob); os.chmod(dest,0o600)
    write(rollback/'image.json',{'imageId':oldimage,'revision':revision})
    swapped = False; paused = False; deployed = False
    try:
        write(probe/'config.json',cfg,1000)
        print('3/5 隔离验证文字、图片、工具往返；不连接 QQ、不发群消息。',flush=True)
        try:
            out = run(['docker','run','--rm','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',
                '--memory=192m','--cpus=.50','--pids-limit=64','--tmpfs','/tmp:size=16m',
                '-e','QQ_AGENT_DATA_DIR=/data','-v',str(probe)+':/data',
                '-v',str(source/'deploy/deepseek-acceptance.mjs')+':/app/deploy/deepseek-acceptance.mjs:ro',
                candidate,'node','--max-old-space-size=128','/app/deploy/deepseek-acceptance.mjs'],timeout=240)
            acceptance=json.loads(out.decode().splitlines()[-1]); assert acceptance['ok']
            print(json.dumps(acceptance,ensure_ascii=False),flush=True)
        finally:
            # Real preflight spend (including unknown requests) is retained even on failure.
            if (probe/journal.name).exists():
                write(journal,read(probe/journal.name),1000)
        print('4/5 暂停并仅替换 Agent；QQ 和网站保持运行。',flush=True)
        api(old,'pause',{'paused':True}); paused=True
        for _ in range(35):
            s=api(old,'status')
            if not s.get('orchestrator',{}).get('running'): break
            time.sleep(1)
        # Stop only this agent, so no old process can overwrite the private config on shutdown.
        swapped=True
        compose('stop','agent')
        write(cfgfile,cfg,1000)
        write(enablefile,{**enabled,'enabled':False},1000)
        text=(source/'deploy/compose.yaml').read_text().replace('context: ..','context: '+str(source),1)
        composefile.write_text(text)
        run(['docker','tag',candidate,IMAGE])
        compose('up','-d','--no-deps','--no-build','agent')
        ready=wait_ready(cfg)
        if ready.get('paused') is not True or ready.get('companion',{}).get('enabled') is not True: raise RuntimeError('new_agent_policy_not_ready')
        if any(fingerprint(n)!=before[n] for n in PROTECTED): raise RuntimeError('protected_container_changed')
        # Enable restart persistence before releasing the in-memory pause.
        write(enablefile,enabled,1000)
        api(cfg,'pause',{'paused':False,'skipBacklog':True})
        final=api(cfg,'status')
        if final.get('paused') or not final.get('onebot',{}).get('connected'): raise RuntimeError('new_agent_not_online')
        deployed=True
        receipt={'ok':True,'revision':revision,'model':'deepseek-flash','text':True,'image':True,'toolRoundTrip':True,
            'onebotConnected':True,'paused':False,'protectedContainersUnchanged':True,
            'configMode':oct(cfgfile.stat().st_mode&0o777),'budget':final.get('companion'),
            'source':str(source),'backup':'pending'}
        write(ROOT/'private/deepseek-cutover-receipt.json',receipt)
        role_sha=hashlib.sha256(cfg['persona']['roleText'].encode()).hexdigest()
        write(ROOT/'private/data/deepseek-deployment.json',{
            'revision':revision,'personaSha256':role_sha,'model':'deepseek-flash',
            'textVerified':True,'imageVerified':True,'toolRoundTripVerified':True},1000)
        print('5/5 强制创建并读取校验新加密备份。',flush=True)
        backup_started=dt.datetime.now(dt.timezone.utc)
        try:
            run(['systemd-run','--quiet','--wait','--collect','--unit=qq-deepseek-backup-'+revision[:12],
                '-p','Nice=19','-p','IOSchedulingClass=idle','-p','CPUQuota=20%',
                '-p','MemoryHigh=128M','-p','MemoryMax=192M',
                '/usr/bin/python3',str(ROOT/'deploy/backup-worker.py'),'--force'],timeout=1800)
            receipt['backupVerification']=verify_new_backup(revision,role_sha,backup_started)
            receipt['backup']='forced_verified'
        except Exception:
            receipt['backup']='failed_needs_retry'
        write(ROOT/'private/deepseek-cutover-receipt.json',receipt)
        print(json.dumps(receipt,ensure_ascii=False),flush=True)
    except BaseException:
        if swapped and not deployed:
            try:
                compose('stop','agent')
                cfgfile.write_bytes(oldconfig); os.chmod(cfgfile,0o600); os.chown(cfgfile,1000,1000)
                enablefile.write_bytes(oldenable); os.chmod(enablefile,0o600); os.chown(enablefile,1000,1000)
                composefile.write_bytes(oldcompose)
                run(['docker','tag',oldimage,IMAGE])
                compose('up','-d','--no-deps','--no-build','agent')
                wait_ready(old)
                api(old,'pause',{'paused':status['paused'],'skipBacklog':True})
                print(json.dumps({'ok':False,'rolledBack':True}),flush=True)
            except BaseException:
                print(json.dumps({'ok':False,'rolledBack':False,'manualRecovery':str(rollback)}),flush=True)
        elif paused:
            try: api(old,'pause',{'paused':status['paused'],'skipBacklog':True})
            except Exception: pass
        raise
    finally:
        (probe/'config.json').unlink(missing_ok=True)
        # Keep aggregate accounting; remove temporary image and fixture only.
        (probe/'probe.png').unlink(missing_ok=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--revision',required=True);parser.add_argument('--source-dir');parser.add_argument('--key-file');args=parser.parse_args()
    try: main(args.revision,args.source_dir,args.key_file)
    except KeyboardInterrupt: print('{"ok":false,"error":"interrupted"}');sys.exit(1)
    except Exception as exc:
        # Do not echo request bodies, credential-bearing configs or API error payloads.
        print(json.dumps({'ok':False,'error':type(exc).__name__+':'+str(exc)[:120] if isinstance(exc,(RuntimeError,AssertionError)) else type(exc).__name__}));sys.exit(1)
