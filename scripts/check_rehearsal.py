"""Portable, read-only checks for scoped rehearsal studies, draft deltas and private diaries.
Python 3.11+. No playback, execution of study code, network, media extraction or profile writes.
"""
from __future__ import annotations
from pathlib import Path
import argparse
import hashlib
import json
import re
import stat
import sys

FORMAT = "galgame.rehearsal.1"
PLAN = "galgame.rehearsal.plan.1"
ORDER = "balanced-xor-pairs.1"
SCORES = ["rhythm", "emotion", "comprehension", "reuse"]


def need(test, label):
    if not test:
        raise ValueError(label)


def fields(value, keys):
    need(type(value) is dict and set(value) == set(keys.split()), "field set: " + keys)


def number(n, low=0, high=2**53 - 1):
    need(type(n) is int and low <= n <= high, "integer or range")
    return n


def seq(a, lo=1, hi=2000):
    need(type(a) is list and lo <= len(a) <= hi, "list or length")
    return a


def text(s, hi=2000, empty=False):
    need(type(s) is str and len(s) <= hi and "\0" not in s and (s.strip() or empty), "text or length")
    s.encode("utf-8")
    return s


def token(s):
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", text(s, 128)), "identifier")
    return s


def fingerprint(h):
    need(re.fullmatch("[0-9a-f]{64}", text(h, 64)), "sha256")
    return h


def hashed(obj):
    b = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(b.encode()).hexdigest()


def unique(pairs):
    d = dict(pairs)
    need(len(d) == len(pairs), "duplicate JSON key")
    return d


def plain(node, folder=False):
    st = node.lstat()
    ok = stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    need(ok and not getattr(st, "st_file_attributes", 0) & 0x400, "link or special file")
    return st


def read_json(path, pin=None):
    p = Path(path)
    need(plain(p).st_size <= 32 * 1024 * 1024, "oversized input")
    raw = p.read_bytes()
    if pin is not None:
        need(hashlib.sha256(raw).hexdigest() == fingerprint(pin), "external file pin")
    def invalid(_):
        raise ValueError("non-integer JSON number")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_float=invalid, parse_constant=invalid)


def digest_ok(d, fmt, field="digest"):
    need(d["schema"] == fmt and fingerprint(d[field]) ==
         hashed({k: v for k, v in d.items() if k != field}), "schema or internal checksum")


def refs(values):
    result = [text(s, 180) for s in seq(values, 1, 128)]
    need(len(set(result)) == len(result), "duplicate row anchor")
    return result


def plan(batch):
    """Reduce one explicit workstation selection to anchors. Never copy the dialogue into a plan."""
    b = dict(batch)
    embedded = b.pop("selection", None)
    fields(b, "schema work pin source task run first last window goal question rules reply rows scope")
    need(b["schema"] == "yanwai.research.batch.1" and b["task"] == "rehearsal", "select rehearsal first")
    cfg = b["scope"]
    fields(cfg, "length spec")
    spec = seq(cfg["spec"], 4, 4)
    need(spec[0] == 3 and spec[2] == "review" and spec[3] == b["question"], "task version")
    text(spec[1], 100)
    text(spec[3], 1000)
    text(b["goal"], 480, True)
    length = number(cfg["length"], 1, 100000000)
    key = dict(work=token(b["work"]), pin=fingerprint(b["pin"]), task=b["task"], length=length)
    epoch = hashed([key, [fingerprint(b["source"]), spec, 1]])
    first = number(b["first"], 1, length)
    last = number(b["last"], first, min(length, first + 19))
    need(re.fullmatch("[0-9a-f]{24}", text(b["run"])), "run")
    rows = seq(b["rows"], last-first+1, last-first+1)
    need(hashed([key, epoch, b["run"], first-1, last, rows]) == fingerprint(b["window"]), "window binding")
    selected, seen = [], set()
    for i, row in enumerate(rows, first):
        fields(row, "ids scene speaker kind text")
        ids = refs(row["ids"])
        need(not seen.intersection(ids), "selection overlaps")
        seen.update(ids)
        selected.append(dict(unit=i, ids=ids, scene=row["scene"], sourceHash=hashed(row)))
    out = {k: b[k] for k in "work pin source run window first last goal".split()}
    out.update(schema=PLAN, state="selected", rows=selected, pending=["route", "visit", "evidence", "prediction"],
               execution="manual", task="rehearsal")
    out["digest"] = hashed(out)
    if embedded is not None:
        need(hashed(embedded) == hashed(out), "selection disagrees with source")
    return out


def check_plan(obj, batch=None):
    fields(obj, "schema work pin source run window first last goal state rows pending execution task digest")
    digest_ok(obj, PLAN)
    token(obj["work"])
    for field in ("pin", "source", "window"):
        fingerprint(obj[field])
    text(obj["goal"], 480, True)
    need(re.fullmatch("[0-9a-f]{24}", text(obj["run"])), "run")
    need(obj["task"] == "rehearsal" and obj["execution"] == "manual" and obj["state"] == "selected"
         and obj["pending"] == ["route", "visit", "evidence", "prediction"], "plan only")
    a = number(obj["first"], 1, 100000000)
    b = number(obj["last"], a, min(a+19, 100000000))
    used = set()
    for i, r in enumerate(seq(obj["rows"], b-a+1, b-a+1), a):
        fields(r, "unit ids scene sourceHash")
        need(number(r["unit"]) == i and type(r["scene"]) in (int, str), "unit or scene")
        fingerprint(r["sourceHash"])
        ids = refs(r["ids"])
        need(not used.intersection(ids), "duplicate batch anchor")
        used.update(ids)
    if batch is not None:
        need(hashed(plan(batch)) == hashed(obj), "cross-batch selection")
    return dict(status="selection-verified" if batch is not None else "selection-only",
                units=len(obj["rows"]), digest=obj["digest"])


def safe_name(name):
    text(name, 480)
    for part in name.split("/"):
        need(part not in ("", ".", "..") and part[-1] not in ". " and len(part) <= 180 and
             not re.search(r'[\x00-\x1f<>:"\\|?*]', part) and
             not re.fullmatch(r"(?i)(?:aux|prn|nul|con|com[1-9]|lpt[1-9])", part.split(".")[0]),
             "unsafe relative path")


def file_check(root, record):
    root = Path(root).absolute()
    need(root.resolve(strict=True) == root, "root alias")
    plain(root, True)
    p = root / record["path"]
    for parent in p.relative_to(root).parts[:-1]:
        root /= parent
        plain(root, True)
    st = plain(p)
    need(st.st_size == record["bytes"] and p.resolve(strict=True) == p, "asset size or alias")
    with p.open("rb") as f:
        h = hashlib.file_digest(f, "sha256").hexdigest()
    after = plain(p)
    need((st.st_ino, st.st_size, st.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
         and h == record["sha256"], "changed or damaged asset")


def inventory(files, root):
    need(type(files) is dict and 0 < len(files) <= 8192, "inventory")
    missing, names = [], set()
    for i, f in files.items():
        token(i)
        fields(f, "role path bytes sha256")
        need(f["role"] in ("source", "recording", "log", "visual", "voice", "music", "effect",
                           "player", "recipe", "evidence", "receipt"), "file role")
        safe_name(f["path"])
        k = f["path"].casefold()
        need(k not in names, "duplicate path")
        names.add(k)
        number(f["bytes"], 1)
        fingerprint(f["sha256"])
        if root is not None:
            try:
                file_check(root, f)
            except FileNotFoundError:
                missing.append(i)
    return missing


def check_scene(s, asset):
    fields(s, "id route visit entry method source film log durationMs bed bedMs evidence limits rows")
    token(s["id"])
    for k in ("route", "visit", "entry", "limits"):
        text(s[k])
    for item in seq(s["evidence"], 1, 32):
        text(item)
    recorded = s["method"] == "recorded"
    asset(s["source"], "source")
    if recorded:
        asset(s["film"], "recording")
        asset(s["log"], "log")
        number(s["durationMs"], 1)
    else:
        need(s["method"] in ("static", "reconstructed") and
             s["film"] is s["durationMs"] is s["log"] is None, "no observed recording")
    if s["bed"] is None:
        need(s["bedMs"] is None, "orphan music offset")
    else:
        asset(s["bed"], "music")
        number(s["bedMs"])
    rows, anchors, end, idx = {}, set(), 0, 0
    for row in seq(s["rows"], 1, 100):
        fields(row, "n refs sourceHash lengths voiced speech protected inMs outMs stillMs")
        n = number(row["n"], idx+1)
        idx = n
        ids = refs(row["refs"])
        need(not anchors.intersection(ids), "duplicate visit anchor")
        anchors.update(ids)
        fingerprint(row["sourceHash"])
        for width in seq(row["lengths"], 2, 2):
            number(width, 0, 10000)
        need(type(row["speech"]) is bool and type(row["protected"]) is bool, "row flags")
        if row["voiced"] is not None:
            asset(row["voiced"], "voice")
        if row["speech"] or row["voiced"] is not None:
            need(row["protected"], "voice or dialogue unlocked")
        a, b, still = row["inMs"], row["outMs"], row["stillMs"]
        if recorded:
            number(a, end, s["durationMs"])
            end = number(b, a+1, s["durationMs"])
            number(still, a, end)
        else:
            need(a is b is still is None, "inferred timing cannot be recorded timing")
        rows[n] = row
    return rows


def mergeable(rows, n):
    prev = rows.get(n-1)
    return prev is not None and not rows[n]["protected"] and not prev["speech"] and prev["voiced"] is None


def check_effect(change, scene, scenes, index, rows):
    op = change["op"]
    if op == "voice":
        fields(change, "op other pairs")
        other = index[token(change["other"])]
        used, donors = set(), set()
        for pair in seq(change["pairs"], 1, 100):
            a, b = seq(pair, 2, 2)
            src, alt = rows[number(a)], other[number(b)]
            need(src["sourceHash"] == alt["sourceHash"] and src["voiced"] and alt["voiced"] and
                 src["voiced"] != alt["voiced"] and a not in used and b not in donors, "voice pairing")
            used.add(a)
            donors.add(b)
    elif op == "music":
        fields(change, "op other")
        target = scenes[token(change["other"])]
        need(target["bed"] and scene["bed"] != target["bed"], "unchanged music")
    else:
        fields(change, "op at recipe")
        need(op in ("camera", "transition", "framing", "pause", "effect"), "stage change")
        points = [number(n) for n in seq(change["at"], 1, 100)]
        need(sorted(set(points)) == points and all(n in rows for n in points), "effect scope")
        text(change["recipe"])


def check_trial(t, scenes, index):
    fields(t, "id scene kind question prediction falsifier alter caution groups change")
    token(t["id"])
    for k in ("question", "prediction", "falsifier", "alter", "caution"):
        text(t[k])
    scene = scenes[token(t["scene"])]
    rows = index[t["scene"]]
    base = list(rows)
    groups = seq(t["groups"], 1, len(base))
    flat = [number(n) for g in groups for n in seq(g, 1, len(base))]
    ch = t["change"]
    if t["kind"] == "stage":
        need(flat == base and len(groups) == len(base), "stage changed wording or pagination")
        check_effect(ch, scene, scenes, index, rows)
    elif t["kind"] == "page":
        fields(ch, "op")
        need(ch["op"] == "regroup" and flat == base and len(groups) < len(base), "pagination lost text")
        for g in groups:
            need(all(mergeable(rows, n) for n in g[1:]), "joined protected boundary")
    else:
        fields(ch, "op drop")
        dropped = [number(n) for n in seq(ch["drop"])]
        need(t["kind"] == "text" and ch["op"] == "omit" and dropped == sorted(set(dropped)) and
             all(not rows[n]["protected"] for n in dropped) and len(flat) == len(groups) and
             flat == [n for n in base if n not in dropped], "uncontrolled text edit")
    return [len(base), len(groups)]


def validate(manifest, root=None):
    m = manifest
    fields(m, "schema work pin study version provenance protocol files scenes trials digest")
    digest_ok(m, FORMAT)
    token(m["work"])
    fingerprint(m["pin"])
    fingerprint(m["study"])
    token(m["version"])
    prov = m["provenance"]
    fields(prov, "basis links limits")
    need(prov["basis"] in ("prior-release", "planned"), "study origin")
    for link in seq(prov["links"], int(prov["basis"] == "planned"), 2000):
        fingerprint(link)
    need(len(set(prov["links"])) == len(prov["links"]), "duplicate selections")
    text(prov["limits"])
    rules = m["protocol"]
    fields(rules, "baseline order scores player missing draft")
    need(rules["order"] == ORDER and rules["scores"] == SCORES and rules["missing"] == "skip" and
         rules["draft"] == "separate" and rules["baseline"] == "reconstruction", "protocol")
    files = m["files"]
    missing = inventory(files, root)
    def asset(key, role):
        need(token(key) in files and files[key]["role"] == role, "wrong file role")
    if rules["player"] is not None:
        asset(rules["player"], "player")
    scenes, index, counts, by_trial = {}, {}, {}, {}
    for s in seq(m["scenes"]):
        rows = check_scene(s, asset)
        ident = s["id"]
        need(ident not in scenes, "duplicate scene")
        scenes[ident], index[ident] = s, rows
    effects = set()
    for t in seq(m["trials"], 0):
        sizes = check_trial(t, scenes, index)
        key = t["id"]
        need(key not in counts, "duplicate comparison")
        counts[key] = sizes
        by_trial[key] = t["scene"]
        if t["kind"] == "stage":
            need(t["scene"] not in effects, "ambiguous draft stage option")
            effects.add(t["scene"])
            if t["change"]["op"] == "voice":
                for a, b in t["change"]["pairs"]:
                    left = index[t["scene"]][a]["voiced"]
                    right = index[t["change"]["other"]][b]["voiced"]
                    need(files[left]["sha256"] != files[right]["sha256"], "identical voice assets")
    if rules["player"] is not None:
        need(set(by_trial.values()) == set(scenes), "player scenes without trials")
    state = "metadata-only" if root is None else "degraded" if missing else "files-verified"
    return dict(status=state, scenes=len(index), rows=sum(map(len, index.values())), trials=len(counts),
                recordings=sum(s["method"] == "recorded" for s in scenes.values()),
                files=len(files), missing=missing), counts, by_trial


def check_links(m, plans):
    """Check anchor coverage only. Branch and performance claims still require human review."""
    validate(m)
    need(m["provenance"]["basis"] == "planned", "legacy study has its own signed inventory")
    links = m["provenance"]["links"]
    found = set()
    selected = set()
    for obj in plans:
        check_plan(obj)
        need(all(obj[k] == m[k] for k in ("work", "pin")) and obj["digest"] not in found, "plan scope")
        found.add(obj["digest"])
        selected.update(i for row in obj["rows"] for i in row["ids"])
    used = {i for s in m["scenes"] for row in s["rows"] for i in row["refs"]}
    need(len(links) == len(found) and set(links) == found and used <= selected, "incomplete selection")
    return dict(selections=len(found), used=len(used), selected=len(selected))


def audit_diary(m, obj):
    """Audit the exported private envelope only. No notes, vote identifiers or raw scores in the output."""
    _, counts, scenes = validate(m)
    fields(obj, "schema work pin study events check")
    digest_ok(obj, "yanwai.stage.diary.1", "check")
    need(m["protocol"]["player"] and all(m[k] == obj[k] for k in ("work", "pin", "study")), "diary scope")
    from rehearsal_votes import audit
    return audit(obj["events"], counts, scenes)


def units(s):
    return len(s.encode("utf-16-le"))//2


def audit_draft(m, obj):
    validate(m)
    fields(obj, "schema study scene cut")
    need(obj["schema"] == "yanwai.rehearsal.draft.1" and m["study"] == obj["study"], "draft scope")
    scene = {s["id"]: s for s in m["scenes"]}[token(obj["scene"])]
    rows = {r["n"]: r for r in scene["rows"]}
    c = obj["cut"]
    fields(c, "stage changes")
    need(type(c["stage"]) is bool and (not c["stage"] or any(
        t["kind"] == "stage" and t["scene"] == obj["scene"] for t in m["trials"])), "stage unavailable")
    changes = c["changes"]
    need(type(changes) is dict and set(changes) <= {str(n) for n in rows}, "invalid draft anchor")
    for q, v in changes.items():
        n = int(q)
        r = rows[n]
        need(type(v) is dict and 0 < len(v) and set(v) <= {"drop", "join", "ja", "zh", "hold"}, "change fields")
        if "drop" in v:
            need(v["drop"] is True and not r["protected"], "locked frame")
        if "join" in v:
            need(v["join"] is True and mergeable(rows, n) and not v.get("drop") and
                 not changes.get(str(n-1), {}).get("drop"), "join boundary")
        if "hold" in v:
            need(number(v["hold"]) in (350, 700, 1400), "hold duration")
        for lang in ("ja", "zh"):
            if lang in v:
                need(not r["speech"] and not r["voiced"] and units(text(v[lang], 110)) <= 110, "locked text")
    pages = width = 0
    for n, r in rows.items():
        v = changes.get(str(n), {})
        if not v.get("join"):
            width = 0
            pages += int(not v.get("drop"))
        width += max(units(v[k]) if k in v else r["lengths"][j] for j, k in enumerate(("ja", "zh")))
        need(width <= 120, "combined text over 120 UTF-16 units")
    need(pages > 0, "empty cut")
    return dict(pages=pages, changes=len(changes), stage=c["stage"], eligibleForVote=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("plan", help="make an anchor-only plan from an explicit selection")
    select.add_argument("batch", type=Path)
    select.add_argument("--out", type=Path, help="new private path, exclusive creation")
    att = commands.add_parser("selection", help="check a manual plan, optionally against the matching batch")
    att.add_argument("selection", type=Path)
    att.add_argument("--batch", type=Path)
    check = commands.add_parser("verify", help="verify a study, optional media and one private export")
    check.add_argument("study", type=Path)
    check.add_argument("--root", type=Path, help="edition folder, verify referenced bytes")
    check.add_argument("--sha256", help="independently held file digest")
    check.add_argument("--selection", type=Path, action="append", help="provide each selected plan for anchor coverage")
    extra = check.add_mutually_exclusive_group()
    extra.add_argument("--diary", type=Path)
    extra.add_argument("--draft", type=Path)
    a = parser.parse_args()
    if a.command == "selection":
        result = check_plan(read_json(a.selection), read_json(a.batch) if a.batch else None)
    elif a.command == "plan":
        p = plan(read_json(a.batch))
        check_plan(p)
        if a.out:
            with a.out.open("xb") as f:
                f.write(json.dumps(p, ensure_ascii=False, indent=2).encode() + b"\n")
        result = dict(status="selected", units=len(p["rows"]), digest=p["digest"], saved=bool(a.out))
    else:
        m = read_json(a.study, a.sha256)
        result, _, _ = validate(m, a.root)
        result["pinned"] = a.sha256 is not None
        result["selection"] = "prior-release" if m["provenance"]["basis"] == "prior-release" else "unverified"
        if a.selection:
            result["selection"] = check_links(m, (read_json(p) for p in a.selection))
        if a.diary:
            result["diary"] = audit_diary(m, read_json(a.diary))
        if a.draft:
            result["draft"] = audit_draft(m, read_json(a.draft))
    print(json.dumps(result, ensure_ascii=False))
    return 3 if result.get("missing") else 0


if __name__ == "__main__":
    try:
        # This also works with the isolated portable interpreter (-I -S).
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.exit(main())
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, RecursionError, OSError, OverflowError) as exc:
        # No raw user input (including notes, labels and local paths) on failure.
        print("Invalid rehearsal input or unavailable file (" + type(exc).__name__ + ").", file=sys.stderr)
        sys.exit(2)
