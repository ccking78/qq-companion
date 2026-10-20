"""Stop only this Compose project if host memory or the protected website is unhealthy."""
import datetime,json,pathlib,shutil,subprocess,sys,time
ROOT=pathlib.Path('/opt/qq-companion')
STOP=ROOT/'private/resource-stop.private.json'
COMPOSE=['docker','compose','--env-file',str(ROOT/'private/stack.env'),'-f',str(ROOT/'deploy/compose.yaml')]

def snapshot():
    mem={s.split(':')[0]:int(s.split(':')[1].split()[0]) for s in pathlib.Path('/proc/meminfo').read_text().splitlines()}
    policy=json.loads((ROOT/'private/protected-site.private.json').read_text())
    p=subprocess.run(['docker','inspect',policy['container']],capture_output=True,text=True,timeout=10)
    site=False
    if p.returncode==0:
        c=json.loads(p.stdout)[0]
        site=c['State']['Running'] and c['State'].get('Health',{}).get('Status')=='healthy' and (c['Config'].get('Labels') or {}).get('com.docker.compose.project')==policy['project']
    p=subprocess.run(['docker','ps','-q','--filter','label=com.docker.compose.project=qq-companion'],capture_output=True,text=True,timeout=10)
    if p.returncode:raise RuntimeError('Cannot inspect companion containers')
    return {'available_mib':mem['MemAvailable']//1024,'disk_free_mib':shutil.disk_usage(ROOT).free//(1024**2),'site_healthy':site,'companion_running':bool(p.stdout.strip())}

def reasons(s,preflight=False):
    limit=900 if preflight and not s['companion_running'] else 180
    return [label for failed,label in [(s['available_mib']<limit,'low_memory'),(s['disk_free_mib']<1024,'low_disk'),(not s['site_healthy'],'website_unhealthy')] if failed]

if __name__=='__main__':
    if '--preflight' in sys.argv:
        if STOP.exists():raise SystemExit('Companion has a resource stop marker; review it before clearing')
        s=snapshot();bad=reasons(s,True)
        print(json.dumps({'preflight':s,'blocked':bad}),flush=True)
        raise SystemExit(1 if bad else 0)
    website_failures=0
    while True:
        try:
            s=snapshot();bad=reasons(s)
            website_failures=website_failures+1 if 'website_unhealthy' in bad else 0
            if website_failures<3:bad=[v for v in bad if v!='website_unhealthy']
            if bad and s['companion_running']:
                STOP.write_text(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reasons':bad,'snapshot':s},indent=2))
                subprocess.run(COMPOSE+['stop','--timeout','10'],check=True,capture_output=True,timeout=35)
                print(json.dumps({'companion_stopped':bad}),flush=True)
        except Exception as e:
            print(json.dumps({'guard_error':type(e).__name__}),flush=True)
        time.sleep(10)
