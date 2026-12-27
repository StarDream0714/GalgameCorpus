"""Offline, read-only inspection of a GalgameCorpus recovery tree or ZIP. Never executes packaged code."""
import argparse, contextlib, hashlib, json, re, sys, zipfile
from pathlib import Path, PurePosixPath
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import relative,fold,check_node
from sample06 import inspect06
def check(ok,reason):
    if not ok:raise ValueError(reason)
def valid(name):
    check(isinstance(name,str)and name and '\\'not in name and ':'not in name and '\0'not in name,'invalid file name')
    p=PurePosixPath(name)
    check(not p.is_absolute()and '..'not in p.parts and name==str(p)and all(x.rstrip(' .')==x for x in p.parts),'unsafe path')
    return relative(name)
def sha(f):
    h=hashlib.sha256()
    for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def no_dupes(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,'duplicate JSON key')
        out[k]=v
    return out
def inspect(src,known=None):
    check_node(Path(src));p=Path(src).resolve(strict=True)
    with contextlib.ExitStack()as guard:
        if p.is_file():
            if known:
                with p.open('rb')as f:check(sha(f)==known.lower(),'ZIP digest mismatch')
            pack=guard.enter_context(zipfile.ZipFile(p))
            names={};size=0
            check(len(pack.infolist())<=4096,'too many archive members')
            for info in pack.infolist():
                check(info.filename==info.orig_filename and not info.flag_bits&1,'invalid name or unavailable')
                check((info.external_attr>>16)&0o170000!=0o120000,'link')
                size+=info.file_size
                check(size<=2*1024**3,'legacy archive size cap')
                if info.is_dir():
                    check(info.filename.startswith('kit/'),'outside kit');valid(info.filename[:-1]);continue
                check(info.filename.startswith('kit/'),'expected kit/ root')
                key=valid(info.filename[4:])
                check(key not in names and (info.external_attr>>16)&0o170000!=0o120000,'duplicate or linked archive member')
                check(not info.flag_bits&1,'protected member unavailable')
                names[key]=info.file_size
            def opening(key):return pack.open('kit/'+valid(key),'r')
        else:
            check(not known,'an external ZIP digest requires a ZIP file')
            check(p.is_dir(),'missing kit')
            def item(key):
                f=p/valid(key)
                for parent in [f]+list(f.parents):
                    if parent==p:break
                    check_node(parent)
                check(f.resolve(strict=True).is_relative_to(p)and not f.is_symlink()and f.is_file(),'not an internal file')
                return f
            names=None
            def opening(key):return item(key).open('rb')
        def read(key,limit=16*1024*1024):
            with opening(key)as f:buf=f.read(limit+1)
            check(len(buf)<=limit,'metadata too large')
            return json.loads(buf.decode('utf-8-sig'),object_pairs_hook=no_dupes)
        m=read('manifest.json')
        check(m['schema'] in ('galgame.recovery.0.4','galgame.recovery.0.5','galgame.recovery.0.6'),'unsupported schema')
        files=m['files']
        check(isinstance(files,dict)and files and 'manifest.json'not in files,'empty or self-referencing manifest')
        check(len({fold(valid(k))for k in files})==len(files),'case collision')
        if names is None:
            listed=set()
            for node in p.rglob('*'):
                check_node(node)
                if node.is_file():listed.add(node.relative_to(p).as_posix())
            check(listed==set(files)|{'manifest.json'},'missing or unlisted file in kit')
        total=0
        for key,meta in files.items():
            n=meta['bytes'];h=meta['sha256']
            check(type(n)is int and n>=0 and re.fullmatch('[a-f0-9]{64}',h),'invalid size or digest')
            actual=names.get(key)if names is not None else item(key).stat().st_size
            check(actual==n,'member size mismatch')
            with opening(key)as f:check(sha(f)==h,'member hash mismatch')
            total+=n
        if names is not None:check(set(names)==set(files)|{'manifest.json'},'unlisted archive member')
        result=dict(schema=m['schema'],verified_files=len(files),verified_bytes=total,
          source='zip'if names is not None else 'tree',external_digest_checked=bool(known),
          source_loss='not_assessed',limitations='integrity and selected links only, no engine, playback or model verification')
        if m['schema'].endswith('0.6'):
            result.update(inspect06(files,read,opening,check))
        if m['schema'].endswith('0.5'):
            for key in ['data/media.json','data/rows.json','data/boundary.json']:
                check(key in files,'missing semantic layer')
            media=read('data/media.json');rows=read('data/rows.json');d=read('data/boundary.json')
            def obj(o):
                h=o['sha256'];k=valid(o['path'])
                check(k=='objects/'+h[:2]+'/'+h and k in files and
                 files[k]['sha256']==h and files[k]['bytes']==o['bytes'],'object reference')
            voices=set();ids=set();wrappers=0
            for q in media['scripts']:
                obj(q['member_object']);obj(q['decoded_object'])
            for a in media['items']:
                check(a['id']not in ids,'duplicate media id')
                ids.add(a['id']);o=a['member_object'];obj(o)
                start=a['payload']['offset']
                check(type(start)is int and 0<=start<=o['bytes'] and start+a['payload']['bytes']==o['bytes'],'payload range')
                with opening(o['path'])as f:
                    if start:
                        h=hashlib.sha256()
                        left=start
                        while left>0:
                            b=f.read(min(left,1024*1024))
                            check(b,'prefix truncated')
                            h.update(b);left-=len(b)
                        check(h.hexdigest()==a['prefix_sha256'],'prefix hash')
                        wrappers+=1
                    check(sha(f)==a['payload']['sha256'],'payload hash')
                if a['kind']=='voice':
                    e=a['voice_event'];v=a['voice_locator'];r=rows[e]
                    check(e not in voices and r['asset_id']==a['id'] and r['work']==a['work'] and
                       r['site']==v['site'] and r['speaker']==v['speaker'] and r['sha256']==v['source_sha256'],'voice link')
                    voices.add(e)
            for a in media['derivatives']:
                obj(a['object']);check(a['origin']in ids,'missing origin')
            for w in d['windows'].values():
                check(w['end']-w['begin']+1==len(w['events']),'window length')
                for n,e in enumerate(w['events'],w['begin']):
                    r=rows[e];check(r['seq']==n and r['scene']==w['scene']and r['work']==w['work']and r['script']==w['script'],'wrong window')
            roles=0
            for f in d['claims']:
                check(f['access']in ['role','reader']and f['evidence']and f['after_inclusive']==f['evidence'][-1],'unsupported fact')
                if f['access']=='reader':
                    check(not f['holder'],'private material in actor knowledge');continue
                w=d['windows'][f['window']];r=rows[f['after_inclusive']]
                check(f['holder']==w['actor']and f['edition']==w['edition'] and f['path']==w['path']and
                 r['kind']=='dialogue'and f['source_actor']==r['speaker']and f['review']=='manual_sample','wrong actor or unreviewed')
                check(all(e in w['events']and rows[e]['seq']<=r['seq']and rows[e]['kind']in ('dialogue','control')for e in f['evidence']),'future or private evidence')
                end=f['before_exclusive']
                check(end is None or end in w['events']and rows[end]['seq']>r['seq'],'invalid interval')
                roles+=1
            result.update(positions=len(rows),materials=len(ids),voice_links=len(voices),wrappers=wrappers,
                          role_claims=roles,reader_claims=len(d['claims'])-roles)
        return dict(status='pass',**result)
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input',type=Path)
    ap.add_argument('--zip-sha256',help='optional independently stored SHA-256 of ZIP')
    args=ap.parse_args()
    try:result=inspect(args.input,args.zip_sha256)
    except Exception as e:
        why=str(e)[:90]if type(e)is ValueError else type(e).__name__
        print(json.dumps(dict(status='fail',reason=why)),file=sys.stderr);return 2
    print(json.dumps(result,indent=2,ensure_ascii=False));return 0
if __name__=='__main__':sys.exit(main())
