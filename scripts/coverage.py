"""Measure declared range and cue coverage and compare two sealed editions. Does not visit game files."""
from pathlib import Path
import argparse,sys,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
from check_release import Check,batches
def audit(root):
    check=Check(root);summary=check.run()
    manifest=check.manifest;tables=check.tables
    def records(k):
        for t in manifest['tables'].get(k,[]):
            yield from batches(local(check.root,t['path']),t)
    matches=collections.defaultdict(list)
    for b in records('bindings'):
        matches[(b['event'],b['cue'])].append(b)
    counts=collections.Counter();gaps=[]
    for key,r in tables['events'].items():
        if r['cues']is None:counts['events_without_inventory']+=1;continue
        require(type(r['cues'])is list,'cue list')
        for i,c in enumerate(r['cues']):
            require(type(c)is str and c,'empty cue')
            rows=matches[(key,c)]
            hits={b['asset']for b in rows if b['status']=='confirmed'}
            if not rows:state='no_binding'
            elif len(hits)>1 or any(x['status']=='ambiguous'for x in rows):state='multiple_or_ambiguous'
            elif len(hits)==1:state='confirmed'
            else:state='unconfirmed'
            counts['occurrences']+=1;counts[state]+=1
            if state!='confirmed':gaps.append(dict(event=key,index=i,cue=c,state=state))
    members={};ranges=collections.defaultdict(list)
    for key,m in tables['members'].items():
        s=tables['sources'][m['source']]
        members[key]=dict(path=s['path'],name=m['name'],offset=m['offset'],length=m['length'],scope=m['scope'],
                          stored=m['stored'],decoded=m.get('decoded'),method=m['method'])
        ranges[(s['path'],m['name'],s['bytes'],m['offset'],m['length'],m['scope'])].append(key)
    stats=collections.Counter(x['scope']for x in members.values())
    information=dict(work=manifest['work'],edition=manifest['edition'],revision=manifest['revision'],
                     manifest_sha256=file_hash(check.root/'release.json'),member_scopes=dict(stats),cues=dict(counts),cue_gaps=gaps,
                     unresolved=summary['unresolved'],declared_gaps=manifest['gaps'],complete_game='not_assessed',deletion='not_assessed')
    return information,members,ranges
def compare(root,plan=None,previous=None,playback=None):
    info,members,ranges=audit(root)
    if playback is not None:
        require(playback['schema']=='galgame.playback.1'and type(playback['records'])is dict,'playback receipt')
        done=set()
        for r in playback['records'].values():
            if r['started']is True and r['paused']is True and 0<r['milliseconds']<float('inf'):
                done.add(sha(r['payload_sha256']))
        entry=read_json(directory(root)/'release.json')
        linked={r['asset'] for t in entry['tables'].get('bindings',[])for r in batches(local(directory(root),t['path']),t) if r['status']=='confirmed'}
        sound={r['id']:r['payload_sha256']for t in entry['tables'].get('assets',[])for r in batches(local(directory(root),t['path']),t)
               if r['kind']in ('voice','se','audio','bgm')and r['id']in linked}
        info['playback']=dict(player=playback['player'],mode=playback['mode'],receipt_sha256=dig(canonical(playback)),
                              linked_sounds=len(sound),matched_assets=sum(h in done for h in sound.values()),
                              missing=[k for k,h in sound.items()if h not in done])
    if plan is not None:
        require(plan['schema']=='galgame.ranges.1' and plan['edition']==info['edition'],'wrong plan edition')
        require(type(plan['items'])is list and 0<len(plan['items'])<=natural(plan['max_members'],1),'item count')
        seen=set();counts=collections.Counter();rows=[];total=0;satisfied=0
        for x in plan['items']:
            name=atom(x['id']);require(fold(name)not in seen,'duplicate ID');seen.add(fold(name))
            typ={'member':'whole','slice':'slice','index':'index','container':'container'}[x['kind']]
            a=natural(x['offset']);n=natural(x['length'],1);size=natural(x['container_bytes'],1)
            require(a+n<=size,'range exceeds source')
            total+=n
            found=ranges[(relative(x['path']),x['member'],size,a,n,typ)]
            expected=sha(x['sha256']) if 'sha256'in x else None
            if not found:state='absent'
            elif len(found)!=1:state='ambiguous'
            elif expected is None:state='locator_only'
            elif expected!=members[found[0]]['stored']:state='different_digest'
            else:state='digest_match';satisfied+=n
            counts[state]+=1
            rows.append(dict(id=name,state=state,matching_members=found))
        require(total<=natural(plan['max_bytes'],1),'byte budget')
        info['plan']=dict(batch=atom(plan['batch']),sha256=dig(canonical(plan)),items=len(rows),bytes=total,matched_bytes=satisfied,
                          states=dict(counts),all_digests_matched=(counts['digest_match']==len(rows)),rows=rows)
    if previous:
        old,prior,_=audit(previous)
        require(old['work']==info['work'],'different work')
        m=read_json(directory(root)/'release.json')
        if m['mode']=='incremental':require(m['parent_release_sha256']==old['manifest_sha256'],'wrong parent')
        groups=collections.defaultdict(list)
        for key in sorted(set(prior)|set(members)):
            if key not in members:s='no_longer_listed'
            elif key not in prior:s='new'
            elif prior[key]['stored']!=members[key]['stored']:s='source_bytes_changed'
            elif prior[key]['decoded']!=members[key]['decoded']:s='decoding_changed'
            elif prior[key]!=members[key]:s='locator_or_recipe_changed'
            else:s='same_member_record'
            groups[s].append(key)
        info['delta']=dict(against=old['manifest_sha256'],groups=dict(groups),basis='same member ID, review semantic correspondences separately')
    return dict(status='measured',**info)
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('root',type=Path)
    ap.add_argument('--plan',type=Path);ap.add_argument('--previous',type=Path)
    ap.add_argument('--playback',type=Path)
    ap.add_argument('--require-matches',action='store_true',help='exit 3 unless each declared planned range was matched by digest')
    a=ap.parse_args()
    try:
        require(not a.require_matches or a.plan,'missing plan')
        result=compare(a.root,read_json(a.plan)if a.plan else None,a.previous,read_json(a.playback)if a.playback else None)
    except Exception as e:
        print(json.dumps(dict(status='fail',reason=str(e)[:155]),ensure_ascii=False),file=sys.stderr);return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 3 if a.require_matches and not result['plan']['all_digests_matched']else 0
if __name__=='__main__':sys.exit(main())
