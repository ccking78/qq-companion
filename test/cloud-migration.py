import hashlib,importlib.util,json,pathlib,tempfile
spec=importlib.util.spec_from_file_location('migration','deploy/prepare-private.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
with tempfile.TemporaryDirectory(prefix='qq-migration-',dir=pathlib.Path.cwd().parent) as tmp:
    root=pathlib.Path(tmp);source=root/'source';source.mkdir();(source/'sticker-images').mkdir()
    sticker=source/'sticker-images/face.png';sticker.write_bytes(b'fixture-sticker-bytes')
    cfg={'allow':{'groups':['456'],'private':[]},'allowAllWhenEmpty':False,'api':{'apiKey':'fixture-key','model':'mock','label':'小鲸鱼'},'server':{},'snowluma':{},'proactive':{},'tools':{}}
    (source/'config.json').write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
    (source/'stickers.json').write_text(json.dumps([{'id':'fixture','url':sticker.as_uri(),'localFile':sticker.as_uri()}]),encoding='utf-8')
    (source/'messages').mkdir();(source/'messages/test.json').write_text(json.dumps({'text':'保留中文记忆'}))
    before={p.relative_to(source):hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('*') if p.is_file()}
    (source/'qq-agent.lock').write_text('1234')
    try:mod.prepare(source,root/'blocked','https://cockpit.example/v1','100.64.0.1');raise AssertionError('must reject running profile')
    except ValueError as e:assert 'Stop the source agent' in str(e)
    (source/'qq-agent.lock').unlink()
    out=root/'private';receipt=mod.prepare(source,out,'https://cockpit.example/v1','100.64.0.1')
    assert receipt['rewritten_local_references']==2
    migrated=json.loads((out/'data/stickers.json').read_text())
    assert migrated[0]['url']==migrated[0]['localFile']=='file:///data/sticker-images/face.png'
    assert (out/'data/sticker-images/face.png').read_bytes()==sticker.read_bytes()
    final=json.loads((out/'data/config.json').read_text(encoding='utf-8'))
    assert final['api']['apiKey']=='fixture-key' and final['api']['baseUrl']=='https://cockpit.example/v1'
    assert len(final['server']['token'])>=32 and final['tools']['crossChatSend'] is False
    assert json.loads((out/'data/cloud-enablement.private.json').read_text())['enabled'] is False
    assert (out/'data/messages/test.json').read_bytes()==(source/'messages/test.json').read_bytes()
    assert before=={p.relative_to(source):hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('*') if p.is_file()}
    print('PASS stopped source required, sticker path conversion, SHA integrity, memory retention and paused migration')
