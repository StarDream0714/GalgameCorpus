"""Build a data-only edition on demand from a sealed, SHA-256 addressed objects/ directory."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from storage_plan import plan

MIB = 1 << 20
SCHEMA = "galgame.storage.selection.2"
BASE = frozenset(("text", "display"))
EXTRA = frozenset(("research", "media", "model", "original"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    row = dict(pairs)
    check(len(row) == len(pairs), "duplicate field")
    return row


def raw(row):
    return json.dumps(row, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode("utf8") + b"\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def plain(p, folder=False):
    st = p.lstat()
    check(not getattr(st, "st_file_attributes", 0) & (0x400 | 0x1000 | 0x40000 | 0x400000)
          and (stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
          "unsafe or offline source")
    return st


def real(p):
    p = Path(p).absolute()
    check(p.resolve(strict=True) == p, "unexpected directory alias")
    for d in [p, *p.parents]:
        plain(d, True)
    return p


def member(h):
    return f"objects/{h[:2]}/{h}"


def select(rows, roles=(), tracks=()):
    """Each bundle is independent and contains at most one work and edition."""
    full = plan(rows)
    check(len({(r["work"], r["edition"]) for r in rows}) == 1, "one work and edition per bundle")
    check(set(roles) <= EXTRA, "unknown role")
    tracks = set(tracks)
    present = {r["path"].split("/", 1)[0] for r in rows if r["role"] == "media"}
    check(tracks <= present and not (tracks and "media" in roles), "invalid media selection")
    check(set(roles) <= {r["role"] for r in rows}, "requested role is absent")
    target = BASE.union(roles)
    kept = [r for r in rows if r["role"] in target or
            (r["role"] == "media" and r["path"].split("/", 1)[0] in tracks)]
    check(any(r["role"] == "text" for r in kept), "missing base text")
    data = plan(sorted(kept, key=lambda r: r["path"]))
    catalog = {"schema": SCHEMA, "objects": data["objects"]}
    index = raw(catalog)
    check(len(index) <= 128 * MIB, "split oversized metadata first")
    return dict(schema=SCHEMA, work=rows[0]["work"], edition=rows[0]["edition"],
                resident_bytes=full["resident_bytes"], unique_bytes=full["unique_bytes"],
                transient_bytes=full["transient_bytes"], selected_bytes=data["resident_bytes"],
                stored_bytes=data["unique_bytes"], references=len(kept), objects=len(data["objects"]),
                manifest_sha256=sha(index)), catalog


def transfer(src, size, h, out=None, *, window=False):
    dig = hashlib.sha256()
    remaining = size
    while remaining:
        b = src.read(min(MIB, remaining))
        check(b, "truncated member")
        if out is not None:
            out.write(b)
        dig.update(b)
        remaining -= len(b)
    check((window or not src.read(1)) and dig.hexdigest() == h, "source or output digest differs")


def validate(path, catalog):
    """Recheck independently against a fresh selection from trusted rows, without extracting."""
    expected = raw(catalog)
    before = plain(path)
    with path.open("rb") as f, zipfile.ZipFile(f) as z:
        names = ["selection.json"] + [member(v["sha256"]) for v in catalog["objects"]]
        check(z.namelist() == names and not z.comment, "unexpected entry order or extra members")
        for entry in z.infolist():
            check(entry.compress_type == zipfile.ZIP_STORED and entry.flag_bits == 0 and
                  entry.file_size == entry.compress_size and not entry.is_dir() and
                  entry.external_attr >> 16 == 0o100644, "wrong storage format")
        check(z.getinfo("selection.json").file_size == len(expected) and
              z.read("selection.json") == expected, "selection changed")
        for item in catalog["objects"]:
            entry = z.getinfo(member(item["sha256"]))
            check(entry.file_size == item["size"], "wrong member length")
            with z.open(entry) as src:
                transfer(src, item["size"], item["sha256"])
        f.seek(0)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        check(os.path.samestat(before, os.fstat(f.fileno())), "archive changed")
    after = plain(path)
    check(os.path.samestat(before, after) and before.st_size == after.st_size and
          before.st_mtime_ns == after.st_mtime_ns, "archive changed")
    return digest, before.st_size


def header(name, size):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    info.file_size = size
    return info


def sources(doc):
    if type(doc) is list:
        return doc, {}
    check(isinstance(doc, dict) and doc.get("schema") == "galgame.storage.inventory.2" and
          set(doc) == {"schema", "rows", "windows"}, "unsupported inventory schema")
    rows, windows = doc["rows"], doc["windows"]
    items = {item["sha256"]: item for item in plan(rows)["objects"]}
    check(isinstance(windows, dict) and windows.keys() <= items.keys(), "invalid window reference")
    resolved = {}
    for h, target in windows.items():
        check(type(target) is list and len(target) == 2 and type(target[0]) is str and
              type(target[1]) is int, "invalid window")
        parent, offset = target
        check(parent in items and parent not in windows and offset >= 0 and
              offset + items[h]["size"] <= items[parent]["size"], "chained or out of bounds window")
        resolved[h] = (parent, offset, items[parent]["size"])
    return rows, resolved


def build(root, rows, *, roles=(), tracks=(), destination=None):
    """Preview does not read payloads. Applying never rewrites a sealed object or an existing ZIP."""
    rows, windows = sources(rows)
    report, catalog = select(rows, roles, tracks)
    if destination is None:
        return dict(report, state="preview")
    root, out = real(root), real(destination)
    check(not out.is_relative_to(root) and not root.is_relative_to(out), "separate store and export folders")
    marker = root / "work.json"
    if marker.exists() or marker.is_symlink():
        check(plain(marker).st_size < MIB and
              json.loads(marker.read_text("utf8"), object_pairs_hook=unique) ==
              {"schema": "galgame.storage.work.2", "work": report["work"]}, "work store mismatch")
    name = report["work"] + "-" + report["edition"] + "-" + report["manifest_sha256"][:24] + ".zip"
    target = out / name
    try:
        target.lstat()
    except FileNotFoundError:
        pass
    else:
        h, n = validate(target, catalog)
        return dict(report, state="reused", name=name, sha256=h, bytes=n)
    index = raw(catalog)
    budget = report["stored_bytes"] + len(index) + 512 * (1 + report["objects"]) + 4 * MIB
    check(shutil.disk_usage(out).free >= budget, "insufficient workspace")
    objects = root / "objects"
    plain(objects, True)
    with tempfile.NamedTemporaryFile(dir=out, prefix=".writing-", delete=False) as tmp:
        temp = Path(tmp.name)
        identity = os.fstat(tmp.fileno())
    try:
        with temp.open("r+b") as f:
            check(os.path.samestat(os.fstat(f.fileno()), identity), "temp identity")
            with zipfile.ZipFile(f, "w", allowZip64=True) as z:
                z.writestr(header("selection.json", len(index)), index)
                for item in catalog["objects"]:
                    h, n = item["sha256"], item["size"]
                    parent, offset, size = windows.get(h, (h, 0, n))
                    path = root / member(parent)
                    plain(path.parent, True)
                    st = plain(path)
                    check(st.st_size == size, "source length changed")
                    with path.open("rb") as src, z.open(header(member(h), n), "w") as dst:
                        check(os.path.samestat(st, os.fstat(src.fileno())), "source identity")
                        src.seek(offset)
                        transfer(src, n, h, dst, window=h in windows)
                    check(os.path.samestat(st, plain(path)), "source changed")
            f.flush()
            os.fsync(f.fileno())
        h, n = validate(temp, catalog)
        check(os.path.samestat(plain(temp), identity), "output changed")
        if os.name == "nt":
            os.rename(temp, target)  # fails if a concurrent writer won
        else:
            os.link(temp, target)
        return dict(report, state="created", name=name, sha256=h, bytes=n)
    finally:
        try:
            same = os.path.samestat(temp.lstat(), identity)
        except FileNotFoundError:
            same = False
        if same:
            temp.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inventory", type=Path)
    ap.add_argument("store", type=Path)
    ap.add_argument("--role", choices=sorted(EXTRA), action="append", default=[])
    ap.add_argument("--track", action="append", default=[])
    ap.add_argument("--output", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--pin", help="trusted SHA-256 of the inventory file, required to write")
    args = ap.parse_args()
    check(bool(args.output) == args.apply, "pair --apply and --output")
    check(plain(args.inventory).st_size <= 128 * MIB, "oversized inventory")
    with args.inventory.open("rb") as f:
        buf = f.read(128 * MIB + 1)
    check(len(buf) <= 128 * MIB and (not args.apply or args.pin) and
          (args.pin is None or args.pin == sha(buf)), "untrusted inventory")
    rows = json.loads(buf.decode("utf-8-sig"), object_pairs_hook=unique)
    info = build(args.store, rows, roles=args.role, tracks=args.track, destination=args.output)
    print(json.dumps(dict(info, inventory_sha256=sha(buf)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
