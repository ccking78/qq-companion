"""Copy a stopped Windows companion profile into a fresh Linux deployment directory."""
import argparse,hashlib,json,pathlib,secrets,shutil,urllib.parse


def prepare(source,dest,model_url,cockpit_ip):
    source=source.resolve(strict=True)
    if dest.exists():raise ValueError('Destination must be a new directory')
    if (source/'qq-agent.lock').exists():raise ValueError('Stop the source agent and verify its lock is released before migration')
    cfg=json.loads((source/'config.json').read_text(encoding='utf-8-sig'))
    if len(cfg.get('allow',{}).get('groups',[]))!=1 or cfg['allow'].get('private') or cfg.get('allowAllWhenEmpty') is not False:
        raise ValueError('Expected the approved single-group profile')
    if cfg.get('providers') or cfg.get('dshProviderKeys'):raise ValueError('Unexpected provider credentials; migrate selected credentials explicitly')
    u=urllib.parse.urlsplit(model_url)
    if u.scheme!='https' or not u.hostname or u.path!='/v1':raise ValueError('Expected the private HTTPS Cockpit /v1 endpoint')
    dest.mkdir(parents=True)
    data=dest/'data';data.mkdir()
    hashes={}
    for p in source.rglob('*'):
        rel=p.relative_to(source)
        if p.is_symlink():raise ValueError('Source profile must not contain symlinks')
        if rel.parts[0] in {'logs','qq-agent.lock','session-index-cache.json'}:continue
        target=data/rel
        if p.is_dir():target.mkdir(parents=True,exist_ok=True);continue
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,target)
        hashes[rel.as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    rewritten=0
    def relocate(value):
        nonlocal rewritten
        if isinstance(value,dict):return {k:relocate(v) for k,v in value.items()}
        if isinstance(value,list):return [relocate(v) for v in value]
        if isinstance(value,str) and value.lower().startswith('file:///'):
            old=urllib.parse.unquote(urllib.parse.urlsplit(value).path)
            if len(old)>3 and old[0]=='/' and old[2]==':':old=old[1:]
            old_path=pathlib.Path(old).resolve(strict=True)
            rel=old_path.relative_to(source)
            if rel.parts[0]!='sticker-images':raise ValueError('Local file reference outside the shared sticker directory')
            if hashes[rel.as_posix()]!=hashlib.sha256((data/rel).read_bytes()).hexdigest():raise ValueError('Sticker integrity mismatch')
            rewritten+=1
            return 'file:///data/'+urllib.parse.quote(rel.as_posix())
        return value
    for p in data.rglob('*.json'):
        v=json.loads(p.read_text(encoding='utf-8-sig'))
        moved=relocate(v)
        if moved!=v:p.write_text(json.dumps(moved,ensure_ascii=False,indent=2),encoding='utf-8')
    cfg=json.loads((data/'config.json').read_text(encoding='utf-8'))
    onebot_token=secrets.token_hex(32)
    cfg['api']['baseUrl']=model_url
    cfg['server'].update(port=19310,token=secrets.token_hex(32))
    cfg['snowluma'].update(dir='',autoLaunch=False,wsUrl='ws://napcat:3001',httpUrl='http://napcat:3000',accessToken=onebot_token,httpAccessToken=onebot_token)
    cfg['privacy']={k:False for k in ['communitySync','telemetry','remotePriceFeed']}
    cfg.setdefault('extensions',{})['hotReload']=False
    cfg['proactive']['enabled']=False
    cfg['tools']['crossChatSend']=False
    (data/'config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8')
    (data/'cloud-enablement.private.json').write_text(json.dumps({'version':1,'groups':cfg['allow']['groups'],'enabled':False}),encoding='utf-8')
    (data/'sticker-images').mkdir(exist_ok=True)
    napcat=dest/'napcat';napcat.mkdir()
    for d in ['qq','plugins']:(dest/d).mkdir()
    network={'httpServers':[{'enable':True,'name':'agent-http','host':'0.0.0.0','port':3000,'enableCors':False,'enableWebsocket':False,'messagePostFormat':'array','token':onebot_token,'debug':False}],
       'websocketServers':[{'enable':True,'name':'agent-ws','host':'0.0.0.0','port':3001,'reportSelfMessage':False,'enableForcePushEvent':True,'messagePostFormat':'array','token':onebot_token,'debug':False,'heartInterval':30000}],
       'httpClients':[],'httpSseServers':[],'websocketClients':[],'plugins':[]}
    (napcat/'onebot11.json').write_text(json.dumps({'network':network,'enableLocalFile2Url':False,'musicSignUrl':'','parseMultMsg':False}),encoding='utf-8')
    (napcat/'webui.json').write_text(json.dumps({'host':'0.0.0.0','port':6099,'token':secrets.token_hex(32),'loginRate':3}),encoding='utf-8')
    (dest/'stack.env').write_text('COCKPIT_HOST='+u.hostname+'\nCOCKPIT_IP='+cockpit_ip+'\n',encoding='utf-8')
    receipt={'version':1,'stopped_source':True,'initially_enabled':False,'source_files':len(hashes),'rewritten_local_references':rewritten,
        'sticker_files':sum(k.startswith('sticker-images/') for k in hashes),'source_sha256':hashes,
        'destination_sha256':{p.relative_to(data).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in data.rglob('*') if p.is_file()}}
    (dest/'migration-receipt.private.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    return {k:v for k,v in receipt.items() if not k.endswith('sha256')}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-data',type=pathlib.Path,required=True)
    parser.add_argument('--destination',type=pathlib.Path,required=True)
    parser.add_argument('--model-url',required=True)
    parser.add_argument('--cockpit-ip',required=True)
    args=parser.parse_args()
    print(json.dumps(prepare(args.source_data,args.destination,args.model_url,args.cockpit_ip)))
