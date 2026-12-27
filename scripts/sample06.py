"""No imports from a sample. Read-only structural inspection for the 0.6 format."""
import hashlib,json,re
def inspect06(files,read,opening,check):
    def obj(r):
        k=r['path'];check(k in files and files[k]['bytes']==r['bytes'] and files[k]['sha256']==r['sha256'],'bad object pointer')
        return k
    def buf(path,limit):
        check(path in files and files[path]['bytes']<=limit,'object exceeds metadata bound')
        with opening(path) as f:b=f.read(limit+1)
        check(len(b)<=limit,'object grew');return b
    def signed(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    pv=read('data/preservation.json');rows=read('data/events.json');roles=read('data/roles.json')
    sounds=read('data/voices.json');parts=pv['code'];source={}
    for name,x in parts.items():
        obj(x['stored']);k=obj(x['decoded']);check(x['start']>=0 and x['size']==x['start']+x['stored']['bytes'],'fragment')
        check(0<=x['offset']and x['offset']+x['size']<=pv['archives'][x['pack']]['before']['size'],'container offset')
        if not x['start']:source[name]=k
    seen=set();cache={};memory=0
    for key,q in rows.items():
        file=source[q['file']]
        if file not in cache:
            memory+=files[file]['bytes'];check(memory<=64*1024*1024,'metadata memory cap')
            cache[file]=buf(file,8*1024*1024)
        a,b=q['span'];code=cache[file]
        check(q['id']==key and q['ref']not in seen and q['ref']==q['work']+'.jp1/'+q['file']+'@'+str(q['site']),'event ID')
        seen.add(q['ref'])
        check(0<=q['site']<=a<=b<=len(code) and q['codec']in ['utf-16le','cp932'],'event interval')
        check(hashlib.sha256(code[a:b]).hexdigest()==q['sha256']and code[a:b].decode(q['codec'])==q['raw'],'bad raw span')
    for key,t in sounds['tracks'].items():
        r=rows[key];src=obj(t['stored']);obj(t['play'])
        check(r['ref']==t['ref'] and r['cues']==[t['cue']]and t['cue'].casefold()==t['member'].casefold(),'audio ref')
        check(t['head']in (0,64)and t['head']+t['play']['bytes']==t['stored']['bytes'],'audio prefix')
        a=buf(src,16*1024*1024)[t['head']:]
        check(a[:4]==b'OggS' and hashlib.sha256(a).hexdigest()==t['play']['sha256'],'payload changed')
    for k,f in roles['frames'].items():
        check(files[f['card']]['sha256']==f['card_sha']and files[f['book']]['sha256']==f['book_sha'],'card or book changed')
        face=read(f['card'])['data'];world=read(f['book'])
        check(face['name']==f['person']and all(rows[x]['speaker']==f['person']for x in f['examples']),'identity')
        ent=face['character_book']['entries'];book=world['entries']
        check(len(ent)==len(book)==len(f['mem']),'entries')
        for j,m in enumerate(f['mem']):
            q=roles['facts'][m];e=ent[j];other=book[str(j)]
            check(q['person']==f['person']and f['route']in q['routes']and e['keys']==q['keys']==other['key']and e['content']==q['text']==other['content'],'wrong view')
            prefix,index=f['cut'].split('.')
            for r in q['refs']:
                row=rows[r];check(row['work']==f['work'],'other game')
                if row['chapter']==prefix:check(row['seq']<=int(index),'future')
                if row['chapter']=='P3'and 587<=row['seq']<=604:
                    check((row['seq']<=595 and f['route']in ('N','NB'))or (row['seq']>=596 and f['route']=='R'),'foreign visit')
    check(roles['frames']['UN']['card_sha']==roles['frames']['UR']['card_sha'],'unwitnessed split')
    first=read('eval/inputs.json');lookup={q['id']:q for q in first['cases']};plan=read('eval/plan.json')
    check(plan['inputs']==files['eval/inputs.json']['sha256']and plan['key']==files['eval/answers.json']['sha256'],'run commitment')
    data=read('eval/results.json');models=read('eval/summary.json')['runtimes'];index=set()
    for r in data:
        q=lookup[r['case']];i=(r['case'],r['model'],r['seed'])
        check(i not in index and r['prompt']==q['prompt_sha256']==signed(q['messages'])and models[r['model']]['weight']==r['weight'],'misbound inference')
        index.add(i)
    check(index=={(c,m,s)for c in lookup for m in models for s in first['seeds']},'missing run')
    comparisons=read('eval/comparison.json')['results'];secondary={q['id']:q for q in read('eval/contrast.json')['items']}
    extra=set()
    for x in comparisons:
        q=secondary[x['request_id']];ident=(q['id'],x['model'],x['seed'])
        check(ident not in extra and q['prompt_sha256']==signed(q['messages'])==x['prompt']and q['reuse']==x['reused'],'misbound follow-up')
        extra.add(ident)
    check(extra=={(c,m,s)for c in secondary for m in models for s in first['seeds']},'missing comparison')
    return dict(positions=len(rows),voice_links=len(sounds['tracks']),roles=len(roles['frames']),fragments=len(parts)-len(source),full_members=len(source),
                baseline=len(data),additional=sum(not t['reused']for t in comparisons),work_complete='not_assessed')
