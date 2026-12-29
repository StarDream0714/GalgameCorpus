"""Dry-run by default. Copy declared stored ranges to an isolated immutable batch; no discovery or engine execution."""
from pathlib import Path
import sys,argparse,datetime,tempfile,shutil
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
def plan_jobs(plan,root):
    require(plan.get('schema')=='galgame.ranges.1'and plan['mode']in ('sample','full','incremental'),'unknown plan')
    atom(plan['batch']);atom(plan['edition'])
    require(isinstance(plan.get('scope'),str)and plan['scope'].strip(),'missing scope statement')
    require(type(plan['items'])is list and 0<len(plan['items'])<=natural(plan['max_members'],1),'member budget')
    limit=natural(plan['max_bytes'],1);total=0;seen=set();jobs=[];paths={}
    for i in plan['items']:
        code=relative(atom(i['id'])+'.json')
        require(fold(code)not in seen,'duplicate id');seen.add(fold(code))
        key=relative(i['path']);require(paths.setdefault(fold(key),key)==key,'path collision')
        p=local(root,key);before=with_meta(p)
        require(i['kind']in ('member','container','slice','index'),'bad range type')
        require(isinstance(i['member'],str)and i['member'].strip(),'source label')
        n=natural(i['length'],1);a=natural(i['offset'])
        require(a+n<=before['bytes']==natural(i['container_bytes'],1),'range or edition size')
        require(i['kind']!='container'or (a==0 and n==before['bytes']),'incomplete container')
        if 'mtime_ns'in i:require(natural(i['mtime_ns'])==before['mtime_ns'],'wrong source version')
        if 'sha256'in i:sha(i['sha256'])
        total+=n;require(total<=limit,'byte budget')
        jobs.append((i,p,before))
    return jobs,total
def same_path(a,b):return a.is_relative_to(b)or b.is_relative_to(a)
def ensure_folder(base,part):
    x=base/relative(part)
    x.mkdir(exist_ok=True)
    check_node(x)
    require(x.is_dir()and x.resolve().parent==base,'invalid directory')
    return x
def commit(staged,final):
    check_node(staged)
    if final.exists():
        check_node(final)
        require(final.is_file()and staged.stat().st_size==final.stat().st_size and file_hash(staged)==file_hash(final),'immutable output conflict')
    else:
        # Never replace a file owned by another process. On Windows rename() refuses to overwrite.
        if os.name=='nt':os.rename(staged,final)
        else:os.link(staged,final)
def publish(path,row):
    f=tempfile.NamedTemporaryFile(dir=path.parent,delete=False,prefix='.write-');tmp=Path(f.name)
    try:
        with f:
            f.write(canonical(row)+b'\n');f.flush();os.fsync(f.fileno())
        commit(tmp,path)
    finally:tmp.unlink(missing_ok=True)
def copy(plan,src,out=None,*,pool=None):
    root=directory(src);jobs,n=plan_jobs(plan,root)
    signature=dig(canonical(plan))
    report=dict(schema='galgame.batch.1',plan_sha256=signature,batch=plan['batch'],edition=plan['edition'],mode=plan['mode'],members=len(jobs),bytes=n)
    if pool is not None:report['objects_scope']='work'
    if out is None:return dict(report,action='dry_run',written=0,payload_reads=0)
    out=Path(out).absolute()
    require(not same_path(out.resolve(),root),'source overlaps destination')
    parent=directory(out.parent);where=ensure_folder(parent,out.name)
    require(not same_path(where,root),'overlap')
    store=directory(pool)if pool is not None else where
    if pool is not None:
        require(where.parent==store/'batches' and not same_path(store,root),'unrelated work store')
    if any(where.iterdir()):
        require(read_json(local(where,'plan.json'))==plan,'batch locked to another plan')
    else:publish(where/'plan.json',plan)
    paths=ensure_folder(store,'objects');rec=ensure_folder(where,'receipts')
    done=[];remaining=0;pending=[];count=0;shared=0
    for x,p,before in jobs:
        rfile=rec/(x['id']+'.json')
        if rfile.exists():
            r=read_json(local(where,'receipts/'+rfile.name));h=sha(r['stored'])
            require(r['plan']==signature and r['entry']==x and r['before']==r['after']==before,'resume drift')
            f=local(store,'objects/'+h[:2]+'/'+h)
            require(f.stat().st_size==x['length']and file_hash(f)==h and x.get('sha256',h)==h,'bad prior bytes')
            done.append((x['id'],h))
        else:
            # Only trust a known hash for skipping temporary storage after checking both
            # the resident object and the new source. Preserve a receipt for each claim.
            h=x.get('sha256')
            if pool is not None and h and (paths/h[:2]/h).is_file():
                target=local(store,'objects/'+h[:2]+'/'+h)
                require(target.stat().st_size==x['length'] and file_hash(target)==h,'bad shared object')
                with p.open('rb',buffering=0)as source:
                    require(with_meta(source)==before,'opened other file')
                    source.seek(x['offset']);left=x['length'];d=hashlib.sha256()
                    while left:
                        data=source.read(min(1024*1024,left));require(data,'short read')
                        d.update(data);left-=len(data);count+=len(data)
                    require(with_meta(source)==before and d.hexdigest()==h,'shared source mismatch')
                after=with_meta(local(root,x['path']))
                require(before==after,'source modified')
                publish(rfile,dict(plan=signature,entry=x,before=before,after=after,stored=h,
                                   utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
                done.append((x['id'],h));shared+=1
            else:
                remaining+=x['length'];pending.append((x,p,before))
    require(shutil.disk_usage(where).free>=remaining,'insufficient space')
    for x,p,before in pending:
        f=tempfile.NamedTemporaryFile(dir=where,delete=False,prefix='.chunk-');tmp=Path(f.name)
        try:
            with f,p.open('rb',buffering=0)as srcfile:
                require(with_meta(srcfile)==before,'opened other file')
                srcfile.seek(x['offset']);left=x['length'];d=hashlib.sha256()
                while left:
                    data=srcfile.read(min(1024*1024,left));require(data,'short read')
                    d.update(data);left-=len(data);f.write(data);count+=len(data)
                f.flush();os.fsync(f.fileno())
                require(with_meta(srcfile)==before,'changed during read')
            after=with_meta(local(root,x['path']));h=d.hexdigest()
            require(after==before and h==x.get('sha256',h)and file_hash(tmp)==h,'identity or payload changed')
            dest=ensure_folder(paths,h[:2])/h
            commit(tmp,dest)
            publish(rec/(x['id']+'.json'),dict(plan=signature,entry=x,before=before,after=after,stored=h,utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
            done.append((x['id'],h))
        finally:tmp.unlink(missing_ok=True)
    for i,p,old in jobs:require(with_meta(local(root,i['path']))==old,'source changed by final check')
    require(len(done)==len(jobs),'incomplete')
    publish(where/'batch.json',dict(report,objects=dict(sorted(done))))
    answer=dict(report,action='apply',payload_reads=count,written=len(pending),reused=len(done)-len(pending))
    if pool is not None:answer['shared_hits']=shared
    return answer
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('plan',type=Path);ap.add_argument('source',type=Path)
    ap.add_argument('--apply',action='store_true');ap.add_argument('--output',type=Path)
    args=ap.parse_args()
    try:
        require(args.apply==bool(args.output),'--apply and --output must be paired')
        res=copy(read_json(args.plan),args.source,args.output)
    except Exception as e:
        print(json.dumps({'status':'fail','reason':str(e)[:180]},ensure_ascii=False),file=sys.stderr);return 2
    print(json.dumps(dict(status='pass',**res),ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(main())
