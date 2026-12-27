"""Audit one galgame.release.1 edition. Standard library only, read-only. No parsing of packaged programs."""
from pathlib import Path
import argparse,sys,collections,codecs
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
ORDER=('sources','members','actors','events','assets','bindings','edges','visits','claims','translations','observations','derivations','evaluations')
def text(s):
    require(type(s)is str and s.strip(),'text required');return s
def refs(xs):
    require(type(xs)is list and all(atom(x)for x in xs)and len(set(xs))==len(xs),'reference list');return xs
def truth(x):require(type(x)is bool,'boolean');return x
def batches(p,t):
    count=0;h=hashlib.sha256()
    with p.open('rb')as f:
        while True:
            line=f.readline(4194305)
            if not line:break
            count+=1
            require(len(line)<=4194304 and line.strip(),'bad record length')
            h.update(line);r=loads(line.decode('utf8'))
            require(type(r)is dict,'bad row');yield r
    require(count==natural(t['rows'])and h.hexdigest()==sha(t['sha256']),'shard count/digest')
def projection(visits,claims,actor,at):
    anchor=visits[at];allowed=[]
    for key,q in claims.items():
        if q['holder']!=actor or q['review']!='approved'or q['access']!='actor':continue
        start=visits[q['at']]
        if (start['trace'],start['epoch'])!=(anchor['trace'],anchor['epoch']) or start['seq']>anchor['seq']:continue
        if q.get('until')and visits[q['until']]['seq']<=anchor['seq']:continue
        allowed.append(dict(id=key,text=q['text'],basis=q['basis'],evidence=q['evidence']))
    return allowed
class Check:
    def __init__(self,root,manifest=None):
        self.root=directory(root)
        self.manifest=read_json(local(self.root,'release.json')) if manifest is None else manifest
        self.tables={k:{}for k in ORDER}
        self.ticks=set();self.last={};self.counts=collections.Counter();self.unresolved=collections.Counter()
        self.used={'release.json'} if manifest is None else set();self.dependencies=collections.defaultdict(set);self.seen_refs=set();self.objects={}
    def ref(self,k,h,nullable=False):
        if h is None and nullable:return None
        require(atom(h)in self.tables[k],'unknown '+k+' reference')
        return self.tables[k][h]
    def blob(self,h):
        require(sha(h)in self.objects,'missing blob')
        return self.objects[h]
    def take(self,h,a,n):
        p=self.blob(h);natural(a);natural(n)
        require(n<=4194304 and a+n<=p.stat().st_size,'span outside object or too long')
        with p.open('rb',buffering=0)as f:f.seek(a);b=f.read(n)
        require(len(b)==n,'short read');return b
    def row(self,table,r):
        key=atom(r['id']);db=self.tables[table]
        require(key not in db and r['edition']==self.manifest['edition'],'duplicate ID or edition mismatch')
        stored=r
        if table=='sources':
            relative(r['path']);natural(r['bytes'],1);sha(r['index_sha256'])
            if r.get('sha256')is not None:sha(r['sha256'])
            if not r.get('sha256'):self.unresolved['partial_source_identity']+=1
        elif table=='members':
            s=self.ref('sources',r['source']);text(r['name']);natural(r['offset']);n=natural(r['length'],1)
            require(r['offset']+n<=s['bytes']and self.blob(r['stored']).stat().st_size==n,'member range')
            require(r['scope']in ('whole','slice','container','index'),'member type')
            if r['scope']=='container':
                require(r['offset']==0 and n==s['bytes']and (s.get('sha256')or r['stored'])==r['stored'],'partial/mismatched container')
            if r['scope']=='index':require(r['stored']==s['index_sha256'],'index digest')
            if r['scope']=='slice':self.unresolved['partial_member']+=1
            if r.get('decoded')is not None:self.blob(r['decoded'])
            text(r['method'])
        elif table=='actors':
            text(r['display'])
        elif table=='events':
            m=self.ref('members',r['member']);h=m.get('decoded')or m['stored'];a,b=r['span']
            natural(a);natural(b);op=natural(r['op']);part=natural(r.get('part',0))
            require(op<self.blob(h).stat().st_size and b>=a,'invalid opcode or span')
            loc=(r['member'],op,part);require(loc not in self.seen_refs,'duplicate physical instruction part');self.seen_refs.add(loc)
            self.ref('actors',r.get('speaker'),True)
            require(r['kind']in ('dialogue','thought','narration','choice','system','control','unknown'),'event class')
            block=self.take(h,a,b-a);require(dig(block)==sha(r['span_sha256']),'event bytes')
            if r['kind']in ('control','unknown'):require(r['raw'] is None,'non-text raw')
            else:
                codec=codecs.lookup(r['codec']).name
                require(codec in ('utf-8','utf-16-le','utf-16-be','cp932','shift_jis','gbk','gb18030','big5','euc_jp','cp1252'),'unsupported codec, add adapter')
                require(block.decode(codec)==r['raw'],'text differs from source')
            if r['kind']=='unknown':self.unresolved['unknown_event']+=1
            if r['kind']=='dialogue' and not r.get('speaker'):self.unresolved['unresolved_actor']+=1
            stored={k:r.get(k)for k in ('speaker','kind','member','span_sha256','cues')}
        elif table=='assets':
            m=self.ref('members',r['member']);a,b=r['span'];natural(a);natural(b)
            require(0<=a<b<=m['length'],'asset bounds')
            h=hashlib.sha256()
            with self.blob(m['stored']).open('rb',buffering=0)as f:
                f.seek(a);left=b-a
                while left:
                    part=f.read(min(2**20,left));require(part,'truncated asset');left-=len(part);h.update(part)
            require(h.hexdigest()==sha(r['payload_sha256']),'asset payload')
            text(r['kind'])
        elif table=='bindings':
            ev=self.ref('events',r['event']);text(r['cue']);text(r['role'])
            if ev['cues']is not None:require(type(ev['cues'])is list and r['cue']in ev['cues'],'cue not in event')
            require(r['status']in ('confirmed','candidate','unresolved','ambiguous'),'binding status')
            self.ref('assets',r['asset'],r['status']!='confirmed')
            if r['status']!='confirmed':self.unresolved['binding']+=1
            else:text(r['method'])
            stored=True
        elif table=='edges':
            self.ref('events',r['src']);text(r['kind']);text(r['condition'])
            require(r['support']in ('observed','decoded','inferred','unknown'),'edge support')
            self.ref('events',r['dst'],r['support']=='unknown')
            if r['support']=='unknown':self.unresolved['unknown_edge']+=1
        elif table=='visits':
            event=self.ref('events',r['event']);trace=atom(r['trace']);epoch=atom(r['epoch']);seq=natural(r['seq'])
            require((trace,seq)not in self.ticks,'duplicate trace tick');self.ticks.add((trace,seq))
            need=self.last.get(trace)
            if need is None:require(r['previous']is None and r.get('edge')is None,'first visit')
            else:
                prev=self.ref('visits',r['previous']);arc=self.ref('edges',r['edge'])
                require(need==r['previous']and prev['trace']==trace and prev['seq']<seq,'broken visit chain')
                require(arc['src']==prev['event']and arc['dst']==r['event'],'edge/visit mismatch')
                if arc['kind']in ('reset','rollback','forget','load'):require(epoch!=prev['epoch'],'reset needs fresh epoch')
                if epoch!=prev['epoch']:require(arc['kind']in ('reset','rollback','time_jump','forget','load'),'epoch boundary missing')
                require(epoch==prev['epoch']or (trace,epoch)not in self.seen_epochs,'epoch reuse')
            self.seen_epochs.add((trace,epoch));self.last[trace]=key
            require(r['mode']in ('script','runtime','reconstruction'),'visit mode')
            for a in refs(r['witnesses']):self.ref('actors',a)
            if r['mode']=='runtime':self.blob(r['recording'])
            channel=r.get('presentation','primary')
            require(channel in ('primary','recall','recording','reported','dream','unknown'),'presentation')
            if channel in ('recall','dream'):
                self.ref('actors',r['experiencer'])
                require(r['witnesses']==[r['experiencer']],'mental presentation exposed')
            if event['kind']=='thought':require(all(a==event['speaker']for a in r['witnesses']),'thought leaked')
        elif table=='claims':
            v=self.ref('visits',r['at']);holder=r.get('holder');text(r['text']);text(r['basis'])
            require(r['access']in ('actor','reader','system')and r['review']in ('approved','pending','rejected'),'access or review')
            if r['review']!='approved':self.unresolved['unapproved_claim']+=1
            public=r['access']=='actor'
            if public:
                self.ref('actors',holder);require(r['basis']in ('self','heard','seen','reported','recalled','belief'),'unknown basis')
                text(r['reviewer'])if r['review']=='approved'else None
            else:require(holder is None,'nonactor with holder')
            proof=refs(r['evidence']);require(proof,'no evidence')
            for visit in proof:
                ev=self.ref('visits',visit);q=self.ref('events',ev['event'])
                require(ev['trace']==v['trace']and ev['seq']<=v['seq'],'foreign or future evidence')
                if public:
                    require(ev['epoch']==v['epoch']and holder in ev['witnesses'],'private, reset or absent')
                    require(q['kind']not in ('control','unknown','system','choice'),'system or menu evidence exposed')
                    channel=ev.get('presentation','primary')
                    if channel=='recall':require(r['basis']=='recalled','recall is not new speech')
                    if channel=='dream':require(r['basis']=='belief','dream as direct fact')
                    if channel in ('recording','reported'):require(r['basis']in ('reported','belief'),'indirect knowledge')
                    require(channel!='unknown','unknown presentation')
                    if r['basis']=='self':require(holder==q['speaker'],'incorrect speaker')
                    if q['kind']=='thought':require(holder==q['speaker'],'other mind')
                    if q['kind']=='narration':require(r['basis']=='seen'and text(r['visibility_note']),'unreviewed narration')
                    if r['basis']in ('heard','reported'):require(q['kind']=='dialogue','speech needed')
            if r.get('until'):
                end=self.ref('visits',r['until'])
                require(v['trace']==end['trace']and end['seq']>v['seq'],'claim end')
        elif table=='translations':
            for e in refs(r['events']):self.ref('events',e)
            require(r['events'] and r['status']in ('draft','aligned','reviewed','rejected'),'translation')
            text(r['locale']);text(r['text']);text(r['source_kind'])
            if r['status']=='reviewed':text(r['reviewer'])
            stored=True
        elif table=='observations':
            x=self.ref('visits',r['visit']);text(r['clock']);a,b=r['interval_ms'];natural(a);natural(b);require(b>=a,'time order')
            require(r['mode']==x['mode'],'evidence promotion');self.blob(r['object'])
            stored=True
        elif table=='derivations':
            self.blob(r['output']);require(r['inputs']and type(r['inputs'])is list,'no input')
            for h in r['inputs']:self.blob(h)
            text(r['tool']);text(r['version']);sha(r['recipe_sha256'])
            require(r['output']not in r['inputs'],'self derivation');stored=True
            self.dependencies[r['output']].update(r['inputs'])
        elif table=='evaluations':
            self.ref('visits',r['at']);self.ref('actors',r['actor'])
            text(r['model']);text(r['model_revision']);text(r['stop']);text(r['rubric'])
            self.blob(r['prompt']);self.blob(r['answer']);sha(r['settings_sha256'])
            require(r['origin']in ('inference','fixture','authored'),'eval origin');stored=True
        db[key]=stored;self.counts[table]+=1
    def run(self,actor=None,at=None):
        m=self.manifest;self.seen_epochs=set()
        require(m['schema']=='galgame.release.1'and m['mode']in ('sample','full','incremental'),'wrong schema')
        for name in ['work','edition','revision']:atom(m[name])
        require(m['objects'] and m['tables']and set(m['tables'])<=set(ORDER)and {'sources','members'}<=set(m['tables']),'table manifest')
        text(m['scope']);require(type(m['gaps'])is list and all(text(s)for s in m['gaps']),'gap list')
        if m['mode']=='incremental':sha(m['parent_release_sha256'])
        for h,n in m['objects'].items():
            name='objects/'+sha(h)[:2]+'/'+h
            p=local(self.root,name);require(p.stat().st_size==natural(n)and file_hash(p)==h,'object altered')
            self.objects[h]=p;self.used.add(name)
        for key in ORDER:
            entries=m['tables'].get(key,[])
            require(isinstance(entries,list),'shard list')
            for t in entries:
                s=relative(t['path']);require(s.startswith('tables/'+key+'/')and s.endswith('.jsonl')and s not in self.used,'shard path')
                self.used.add(s)
                for r in batches(local(self.root,s),t):self.row(key,r)
        require(self.tables['sources']and self.tables['members'],'empty evidence')
        import graphlib
        graphlib.TopologicalSorter(self.dependencies).prepare()
        require(bool(actor)==bool(at),'supply actor and at together')
        require(len({fold(f)for f in self.used})==len(self.used),'case collision')
        found=set()
        for node in self.root.rglob('*'):
            check_node(node)
            if node.is_file():found.add(node.relative_to(self.root).as_posix())
        require(found==self.used,'unexpected file in release')
        if actor:
            self.ref('actors',actor);self.ref('visits',at)
            return dict(schema='galgame.role_view.1',work=m['work'],edition=m['edition'],revision=m['revision'],actor=actor,at=at,claims=projection(self.tables['visits'],self.tables['claims'],actor,at))
        return dict(status='pass',schema=m['schema'],edition=m['edition'],mode=m['mode'],objects=len(self.objects),counts=dict(self.counts),unresolved=dict(self.unresolved),declared_gaps=len(m['gaps']),full_coverage='not_assessed',deletion='not_assessed')
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('root',type=Path);ap.add_argument('--actor');ap.add_argument('--at')
    ap.add_argument('--manifest-sha256')
    args=ap.parse_args()
    try:
        if args.manifest_sha256:require(file_hash(local(directory(args.root),'release.json'))==sha(args.manifest_sha256),'wrong release')
        res=Check(args.root).run(args.actor,args.at)
    except Exception as e:
        print(json.dumps(dict(status='fail',reason=str(e)[:155]),ensure_ascii=False),file=sys.stderr);return 2
    print(json.dumps(res,ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(main())
