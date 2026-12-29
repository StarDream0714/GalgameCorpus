"""通用语料存储预检。纯函数，无 IO。

每行恰含 work/edition/role/path/size/sha256。work/edition 限 1-32 位 ASCII
字母数字、连字符、下划线或中间的点。path 为规范相对 POSIX 路径，拒绝绝对路径、. / ..
段、空段、反斜杠、盘符/冒号、控制字符、Windows 非法或保留名及首尾空白/
尾随点，且规范化后忽略大小写全局唯一。size 为非负整数（不含 bool），sha256 为小写
64 位十六进制。同一摘要大小必须一致，否则抛 ValueError。temporary/export
非常驻，仅单独计入 input_bytes/transient_bytes。objects 按 sha256 升序仅列
常驻摘要，refs 保留每个常驻 work/edition/role/path 映射及输入顺序。
"""

import re
import unicodedata
from collections import defaultdict

_FIELDS = frozenset({"work", "edition", "role", "path", "size", "sha256"})
_ROLES = frozenset({"original", "text", "display", "research", "media", "model",
                    "temporary", "export"})
_TRANSIENT = frozenset({"temporary", "export"})
_NAME = re.compile(r"[A-Za-z0-9_-](?:[A-Za-z0-9_-]|[.](?=[A-Za-z0-9_-])){0,31}")
_SHA = re.compile(r"[0-9a-f]{64}")
_BAD_PATH = re.compile(r'[\x00-\x1f\x7f-\x9f<>"\\|?*:]')
_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} |
                      {f"{dev}{n}" for dev in ("COM", "LPT") for n in "0123456789¹²³"})


def _validate(raw: dict, index: int) -> dict:
    if not isinstance(raw, dict) or set(raw) != _FIELDS:
        raise ValueError(f"第 {index} 行字段必须恰为 {sorted(_FIELDS)}")
    row = {}
    for key in ("work", "edition"):
        value = raw[key]
        if not isinstance(value, str) or not _NAME.fullmatch(value) or value.split(".",1)[0].upper() in _RESERVED:
            raise ValueError(f"第 {index} 行 {key} 非法")
        row[key] = value
    role = raw["role"]
    if not isinstance(role, str) or role not in _ROLES:
        raise ValueError(f"第 {index} 行 role 非法")
    row["role"] = role
    path = raw["path"]
    if (not isinstance(path, str) or not path or len(path)>1200 or _BAD_PATH.search(path)
            or any(unicodedata.category(c)=='Cs' for c in path)):
        raise ValueError(f"第 {index} 行 path 非法")
    parts = path.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        raise ValueError(f"第 {index} 行 path 非规范相对路径")
    for part in parts:
        if part != part.strip() or part.endswith(".") or len(part.encode('utf-16-le'))>510:
            raise ValueError(f"第 {index} 行 path 含 Windows 歧义字符")
        if part.split(".", 1)[0].rstrip(" ").upper() in _RESERVED:
            raise ValueError(f"第 {index} 行 path 含 Windows 保留名")
    row["path"] = path
    size = raw["size"]
    if type(size) is not int or size < 0:
        raise ValueError(f"第 {index} 行 size 必须是非负整数")
    row["size"] = size
    sha = raw["sha256"]
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise ValueError(f"第 {index} 行 sha256 必须是小写 64 位十六进制")
    row["sha256"] = sha
    return row


def plan(rows: list[dict]) -> dict:
    """校验语料清单并返回存储去重估算，不修改输入、不产生副作用。"""
    if not isinstance(rows, list):
        raise ValueError("rows 必须是 list")
    input_bytes = resident_bytes = transient_bytes = 0
    sizes: dict[str, int] = {}
    refs_by_sha: dict[str, list[dict]] = defaultdict(list)
    seen_paths: set[str] = set()
    seen_dirs: set[str] = set()
    for index, raw in enumerate(rows):
        row = _validate(raw, index)
        key = unicodedata.normalize('NFC', row["path"]).casefold()
        parent = key
        while "/" in parent:
            parent = parent.rsplit("/", 1)[0]
            if parent in seen_paths:
                raise ValueError(f"第 {index} 行父目录已声明为文件")
            seen_dirs.add(parent)
        if key in seen_paths or key in seen_dirs:
            raise ValueError(f"第 {index} 行 path 重复（忽略大小写）")
        seen_paths.add(key)
        sha, size = row["sha256"], row["size"]
        if sizes.setdefault(sha, size) != size:
            raise ValueError(f"第 {index} 行 sha256 与 size 矛盾")
        input_bytes += size
        if row["role"] in _TRANSIENT:
            transient_bytes += size
            continue
        resident_bytes += size
        refs_by_sha[sha].append({
            "work": row["work"], "edition": row["edition"],
            "role": row["role"], "path": row["path"],
        })
    objects = [
        {"sha256": sha, "size": sizes[sha], "refs": refs_by_sha[sha]}
        for sha in sorted(refs_by_sha)
    ]
    unique_bytes = sum(obj["size"] for obj in objects)
    return {
        "input_bytes": input_bytes,
        "resident_bytes": resident_bytes,
        "unique_bytes": unique_bytes,
        "avoidable_bytes": resident_bytes - unique_bytes,
        "transient_bytes": transient_bytes,
        "objects": objects,
    }
