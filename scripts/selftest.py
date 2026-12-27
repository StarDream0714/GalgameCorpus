"""Exercise only the bundled fictional story and synthetic bytes in a new temporary directory."""
from pathlib import Path
import argparse,sys,tempfile,copy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
from acquire_ranges import copy as acquire
from check_release import Check
from seal_release import assemble
ASSETS=Path(__file__).resolve().parents[1]/'assets'
def dataset():
    parts=['青い旗だよ。','赤い旗だよ。','また会えたね。','（実は、怖かった）','やり直す。']
    files={};db={}
    def blob(data):
        h=dig(data);files[h]=data;return h
    def row(t,k,**data):
        db.setdefault(t,[]).append(dict(id=k,edition='demo.jp',**data))
    pieces=[t.encode('cp932')for t in parts];raw=b''.join(pieces);h=blob(raw)
    row('sources','src',path='test.bin',bytes=len(raw),index_sha256=dig(b''),sha256=h)
    row('members','m',name='test',source='src',offset=0,length=len(raw),scope='container',method='identity',stored=h)
    for a in ('writer','friend','absent'):row('actors',a,display=a)
    a=0
    for i,(t,z) in enumerate(zip(parts,pieces)):
        row('events','e'+str(i),member='m',op=a,span=[a,a+len(z)],codec='cp932',raw=t,span_sha256=dig(z),
            speaker='writer',kind='thought' if i==3 else 'dialogue',cues=['cue']if i==0 else [])
        a+=len(z)
    row('assets','a',member='m',span=[0,2],payload_sha256=dig(raw[:2]),kind='synthetic')
    row('bindings','b',event='e0',asset='a',cue='cue',role='test',status='confirmed',method='fixture')
    for k,i,j in [('blue',0,2),('red',1,2),('mind',2,3),('again',3,4)]:
        row('edges',k,src='e'+str(i),dst='e'+str(j),kind='reset'if i==3 else 'next',support='decoded',condition=k)
    for t,v in [('blue',0),('red',1)]:
        for n,(event,via) in enumerate(zip([v,2,3,4],[None,t,'mind','again'])):
            row('visits',t+str(n),trace=t,epoch='after'if n==3 else 'before',seq=n,mode='script',
                event='e'+str(event),previous=t+str(n-1)if n else None,edge=via,witnesses=['writer']if n==2 else ['writer','friend'])
        row('claims',t,holder='friend',at=t+'0',text=t,basis='heard',review='approved',reviewer='sample',access='actor',evidence=[t+'0'])
    row('claims','only',holder='writer',at='blue2',text='怖い',basis='self',review='approved',reviewer='sample',access='actor',evidence=['blue2'])
    row('claims','early',holder='writer',at='blue0',until='blue1',text='直前',basis='self',review='approved',reviewer='sample',access='actor',evidence=['blue0'])
    row('claims','wait',holder='friend',at='blue1',text='未定',basis='heard',review='pending',access='actor',evidence=['blue1'])
    row('claims','note',holder=None,at='blue2',text='private',basis='analysis',review='approved',access='reader',evidence=['blue2'])
    row('translations','tr',events=['e0','e2'],locale='zh-Hans',text='蓝旗。又见面了。',source_kind='fixture',status='draft')
    row('observations','obs',visit='blue0',mode='script',object=h,clock='synthetic',interval_ms=[0,1])
    output=blob(b'example')
    row('derivations','derived',inputs=[h],output=output,tool='example',version='1',recipe_sha256=dig(b'example-1'))
    row('evaluations','ev',actor='friend',at='blue1',model='example',model_revision='1',prompt=h,answer=output,origin='fixture',
        stop='end',rubric='example',settings_sha256=dig(b'settings'))
    return files,db
def materialize(root,files,db):
    root.mkdir(exist_ok=False)
    for h,b in files.items():
        f=root/'objects'/h[:2]/h;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
    for t,rows in db.items():
        f=root/'tables'/t/'0001.jsonl';f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(b''.join(canonical(r)+b'\n'for r in rows))
def test(w,export=None):
    tests=[]
    def bad(name,fn,pattern):
        try:fn()
        except (ValueError,OSError,KeyError)as exc:
            require(pattern in str(exc),name+' wrong rejection '+str(exc));tests.append(name);return
        raise RuntimeError('accepted '+name)
    plan=read_json(ASSETS/'plan.example.json');src=w/'origin';src.mkdir()
    story=src/'story.txt';story.write_bytes((ASSETS/'sandbox'/'story.txt').read_bytes())
    s=story.read_bytes();where=w/'batch'
    require(acquire(plan,src)['payload_reads']==0 and not where.exists(),'dry run')
    bad('overlap',lambda:acquire(plan,src,src/'new'),'overlap')
    bad('budget',lambda:acquire(dict(plan,max_bytes=1),src),'budget')
    bad('edition_size',lambda:acquire(dict(plan,items=[dict(plan['items'][0],container_bytes=1)]),src),'size')
    bad('wrong_sha',lambda:acquire(dict(plan,items=[dict(plan['items'][0],sha256='0'*64)]),src,w/'mismatch'),'payload changed')
    bad('traversal',lambda:acquire(dict(plan,items=[dict(plan['items'][0],path='../outside')]),src),'escapes')
    bad('key_clash',lambda:loads('{"a":2,"a":1}'),'duplicate')
    require(acquire(plan,src,where)['payload_reads']==plan['max_bytes'],'exact read')
    require(acquire(plan,src,where)['reused']==1,'resume')
    lost=where/'receipts'/'flag.json';lost.unlink()
    require(acquire(plan,src,where)['written']==1 and s==story.read_bytes(),'receipt recovery')
    bad('resume_plan',lambda:acquire(dict(plan,batch='other'),src,where),'locked')
    obj=next((where/'objects').glob('*/*'));obj.write_bytes(bytes(obj.stat().st_size))
    bad('damaged_object',lambda:acquire(plan,src,where),'prior bytes')
    h=read_json(ASSETS/'header.example.json')
    files,db=dataset();base=w/'release';materialize(base,files,db)
    predicted=assemble(base,h)
    require(not(base/'release.json').exists(),'unexpected write')
    real=assemble(base,h,True);require(real['manifest_sha256']==predicted['manifest_sha256'],'preflight changed')
    def ids(who,at):return [x['id']for x in Check(base).run(who,at)['claims']]
    require(ids('friend','blue1')==['blue']and ids('friend','red1')==['red']and not ids('absent','red2'),'split')
    require(not ids('friend','blue3')and ids('writer','blue0')==['early']and not ids('writer','blue1')and ids('writer','blue2')==['only'],'boundaries')
    from coverage import compare
    member=db['members'][0]
    target=dict(id='whole',kind='container',path='test.bin',member='test',offset=0,length=member['length'],container_bytes=member['length'],sha256=member['stored'])
    inventory=dict(plan,max_bytes=member['length'],items=[target])
    report=compare(base,inventory,base)
    require(report['plan']['all_digests_matched']and report['cues']['confirmed']==1 and report['delta']['groups']=={'same_member_record':['m']},'coverage audit')
    voice=copy.deepcopy(db);voice['assets'][0]['kind']='voice'
    media=w/'audio';materialize(media,files,voice);assemble(media,h,True)
    receipt=dict(schema='galgame.playback.1',player='synthetic',mode='fixture',records=dict(a=dict(payload_sha256=voice['assets'][0]['payload_sha256'],milliseconds=1,started=True,paused=True)))
    require(compare(media,playback=receipt)['playback']['matched_assets']==1,'no playback')
    receipt['records']['a']['payload_sha256']='0'*64
    require(compare(media,playback=receipt)['playback']['missing']==['a'],'false playback')
    increment=w/'increment';materialize(increment,files,db)
    assemble(increment,dict(h,mode='incremental',revision='r2',parent_release_sha256=real['manifest_sha256']),True)
    require(compare(increment,previous=base)['delta']['against']==real['manifest_sha256'],'parent missing')
    bad('wrong_parent',lambda:compare(increment,previous=media),'wrong parent')
    bad('other_inventory',lambda:compare(base,dict(inventory,edition='other')),'plan edition')
    require(compare(base,dict(inventory,items=[dict(target,sha256='0'*64)]))['plan']['states']=={'different_digest':1},'wrong digest credited')
    require(compare(base,dict(inventory,items=[dict(target,member='other')]))['plan']['states']=={'absent':1},'missing credited')
    bad('sealed_again',lambda:assemble(base,h,True),'sealed')
    for name,table,index,patch,err in [
        ('foreign_visit','claims',0,dict(evidence=['red0']),'foreign'),('future','claims',0,dict(evidence=['blue1']),'future'),
        ('absent','claims',0,dict(holder='absent'),'absent'),('past_reset','claims',0,dict(at='blue3'),'reset'),
        ('shared_recall','visits',0,dict(presentation='recall',experiencer='friend'),'mental presentation'),
        ('false_live','visits',4,dict(presentation='recall',experiencer='friend',witnesses=['friend']),'recall is not'),
        ('menu','events',0,dict(kind='choice'),'menu'),
        ('thought','visits',2,dict(witnesses=['friend']),'thought'),('without_epoch','visits',3,dict(epoch='before'),'epoch'),
        ('speaker','claims',0,dict(basis='self'),'speaker'),('missing_edge','visits',1,dict(edge='red'),'edge/visit'),
        ('edition','members',0,dict(edition='other'),'edition'),('payload','assets',0,dict(payload_sha256='0'*64),'payload'),
        ('raw','events',0,dict(raw='かな'),'differs'),('cue','bindings',0,dict(cue='other'),'cue'),
        ('simulation','observations',0,dict(mode='runtime'),'promotion'),('unverified','evaluations',0,dict(origin='other'),'eval origin'),
        ('out_of_bounds','events',0,dict(span=[0,999999]),'outside'),('version','derivations',0,dict(version=''),'text required')]:
        c=copy.deepcopy(db);c[table][index].update(patch)
        p=w/name;materialize(p,files,c);bad(name,lambda:assemble(p,h),err)
    extra=base/'private.tmp';extra.write_bytes(b'test')
    bad('unlisted_file',lambda:Check(base).run(),'unexpected');extra.unlink()
    with (base/'tables'/'claims'/'0001.jsonl').open('ab')as f:f.write(b'\n')
    bad('shard_changed',lambda:Check(base).run(),'record length')
    if export:
        materialize(export,files,db)
        require(assemble(export,h,True)['manifest_sha256']==real['manifest_sha256'],'example drift')
    return dict(status='pass',synthetic_only=True,table_types=len(db),negative=len(tests),rejections=tests,read_bytes=plan['max_bytes'],
        views=['blue','red','absent','reset','expiry','inner'],manifest_sha256=real['manifest_sha256'])
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--workspace',type=Path);ap.add_argument('--emit-demo',type=Path)
    args=ap.parse_args()
    if args.emit_demo:require(not args.emit_demo.exists() and directory(args.emit_demo.parent),'demo path must be new')
    with tempfile.TemporaryDirectory(dir=directory(args.workspace)if args.workspace else None,prefix='gal-test-')as tmp:
        result=test(Path(tmp),args.emit_demo)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
