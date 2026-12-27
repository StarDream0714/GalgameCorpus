"""Shared checks for trusted local plans and untrusted data receipts. No commands from input files are run."""
from pathlib import Path,PurePosixPath
import hashlib,json,os,re,stat,unicodedata
def require(v,message):
    if not v:raise ValueError(message)
def pairs(seq):
    d={}
    for k,v in seq:
        require(k not in d,'duplicate JSON key');d[k]=v
    return d
def reject_number(s):raise ValueError('non-finite number')
def loads(buf):
    return json.loads(buf,object_pairs_hook=pairs,parse_constant=reject_number)
def read_json(p,limit=32*1024*1024):
    require(p.stat().st_size<=limit,'metadata too large')
    with p.open('rb')as f:b=f.read(limit+1)
    require(len(b)<=limit,'metadata grew')
    return loads(b.decode('utf-8-sig'))
def canonical(row):
    return json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')
def dig(buf):return hashlib.sha256(buf).hexdigest()
def file_hash(p):
    h=hashlib.sha256()
    with p.open('rb',buffering=0)as f:
        for part in iter(lambda:f.read(2**20),b''):h.update(part)
    return h.hexdigest()
def sha(h):
    require(isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h),'invalid sha256')
    return h
def natural(n,minimum=0):
    require(type(n)is int and n>=minimum,'nonnegative integer required')
    return n
def atom(k):
    require(isinstance(k,str)and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,120}',k)and not k.endswith('.'),'invalid ID')
    return k
def relative(s):
    require(type(s)is str and 0<len(s)<=1200 and not re.search(r'[\x00-\x1f\\:*?"<>|]',s),'invalid relative path')
    p=PurePosixPath(s)
    require(not p.is_absolute() and '..'not in p.parts and s==p.as_posix()and p.parts,'path escapes')
    for part in p.parts:
        require(part.rstrip(' .')==part and not re.fullmatch(r'(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?',part),'reserved path')
    return s
def fold(s):return unicodedata.normalize('NFC',s).casefold()
def check_node(p):
    flags=getattr(p.lstat(),'st_file_attributes',0)
    require(not p.is_symlink()and not(flags&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024)),'link/reparse path')
def directory(p):
    p=Path(p).absolute()
    require(p.is_dir(),'missing folder')
    check_node(p)
    return p.resolve(strict=True)
def local(root,key):
    name=relative(key);f=root
    for part in PurePosixPath(name).parts:
        f=f/part;check_node(f)
    require(f.resolve(strict=True).is_relative_to(root)and f.is_file(),'not internal file')
    return f
def with_meta(p):
    st=p.stat() if isinstance(p,Path)else os.fstat(p.fileno())
    require(stat.S_ISREG(st.st_mode),'regular file only')
    return dict(bytes=st.st_size,mtime_ns=st.st_mtime_ns,file_id=str(st.st_ino),device=str(st.st_dev))
