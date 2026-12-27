"""Inspect a prepared objects + tables tree and optionally seal it once. No source game access."""
from pathlib import Path
import argparse,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_release import Check,ORDER
from acquire_ranges import publish
from common import *
def assemble(root,header,apply=False):
    root=directory(root)
    require(type(header)is dict and not {'tables','objects'}&set(header),'supply only release metadata')
    require(not (root/'release.json').exists(),'already sealed')
    m=dict(header,objects={},tables={})
    root_obj=directory(root/'objects');root_tabs=directory(root/'tables')
    for base in [root_obj,root_tabs]:
        for folder in sorted(base.iterdir()):
            check_node(folder);require(folder.is_dir(),'expected shard subfolder')
            k=folder.name
            if base==root_obj:require(re.fullmatch('[0-9a-f]{2}',k),'object bucket')
            else:require(k in ORDER,'table directory')
            for item in sorted(folder.iterdir()):
                path=item.relative_to(root).as_posix()
                f=local(root,path)
                if base==root_obj:
                    h=sha(f.name)
                    require(h.startswith(k),'object bucket mismatch')
                    m['objects'][h]=f.stat().st_size
                else:
                    require(item.suffix=='.jsonl','shard extension')
                    h=hashlib.sha256();count=0
                    with f.open('rb')as fp:
                        while True:
                            row=fp.readline(4194305)
                            if not row:break
                            require(len(row)<=4194304,'oversize record')
                            h.update(row);count+=1
                    m['tables'].setdefault(k,[]).append(dict(path=path,sha256=h.hexdigest(),rows=count))
    data=canonical(m)+b'\n'
    require(len(data)<=32*1024*1024,'manifest too large, split release')
    summary=Check(root,m).run()
    if apply:
        publish(root/'release.json',m)
        require(file_hash(root/'release.json')==dig(data) and Check(root).run()==summary,'post-write mismatch')
    return dict(summary,manifest_sha256=dig(data),action='sealed'if apply else 'dry_run')
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('root',type=Path);ap.add_argument('header',type=Path)
    ap.add_argument('--apply',action='store_true');a=ap.parse_args()
    try:out=assemble(a.root,read_json(a.header),a.apply)
    except Exception as e:
        print(json.dumps(dict(status='fail',reason=str(e)[:155]),ensure_ascii=False),file=sys.stderr);return 2
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(main())
