"""Plan exact stored ranges. Never guess relationships between transformed or decoded members."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire_ranges as acquire
from common import canonical, dig, directory, file_hash, local, read_json, require, with_meta
from storage_bundle import member, sources
from storage_plan import plan


def tier(row):
    role = row["role"]
    if role in {"text", "display"}:
        return "reading"
    if role == "media":
        return role + "/" + row["path"].split("/", 1)[0]
    return role


def prepare(spec, src):
    require(type(spec) is dict and set(spec) == {"schema", "work", "plan", "uses"} and
            spec["schema"] == "galgame.storage.capture.2", "capture schema")
    intent, uses = spec["plan"], spec["uses"]
    jobs, logical_size = acquire.plan_jobs(intent, directory(src))
    require(type(uses) is dict and set(uses) == {item["id"] for item, _, _ in jobs}, "coverage gap")
    rows = {}
    for item, _, _ in jobs:
        name = item["id"]
        use = uses[name]
        require(type(use) is dict and set(use) == {"role", "path"} and
                use["role"] not in ("temporary", "export"), "no staged or exported objects in capture")
        rows[name] = dict(use, work=spec["work"], edition=intent["edition"],
                          size=item["length"], sha256=item.get("sha256", dig(canonical(item))))
    plan(list(rows.values()))
    require(any(r["role"] == "text" for r in rows.values()), "declare base text")
    # Windows may only point into a parent explicitly requested for the same storage tier.
    # Never bridge gaps or absorb more source bytes than the authorized input.
    def group(item):
        return item["path"], tier(rows[item["id"]])

    order = sorted(intent["items"], key=lambda t: (group(t), t["offset"], -t["length"], t["id"]))
    active, owners, keep = {}, {}, []
    for request in order:
        key = group(request)
        last = active.get(key)
        if last is None or request["offset"] + request["length"] > last["offset"] + last["length"]:
            keep.append(request)
            active[key] = request
        owners[request["id"]] = active[key]
    primary = dict(intent, items=keep, scope=intent["scope"] + " | map " + dig(canonical(spec)))
    report = dict(requested_bytes=logical_size, primary_bytes=sum(r["length"] for r in keep),
                  references=len(order), primary_ranges=len(keep), plan_sha256=dig(canonical(spec)))
    return primary, owners, rows, report


def capture(spec, src, output=None, *, work_store=True):
    primary, owners, rows, report = prepare(spec, src)
    slot = "batches/" + report["plan_sha256"][:24] if work_store else ""
    report["inventory"] = (slot + "/" if slot else "") + "inventory.json"
    if output is None:
        return dict(report, state="preview", payload_reads=0)
    root = Path(output).absolute()
    if work_store:
        require(not acquire.same_path(root.resolve(), directory(src)), "source overlaps destination")
        root = acquire.ensure_folder(directory(root.parent), root.name)
        lock = {"schema": "galgame.storage.work.2", "work": spec["work"]}
        if any(root.iterdir()):
            require(read_json(local(root, "work.json")) == lock, "different or unmarked work store")
        else:
            acquire.publish(root / "work.json", lock)
        acquire.ensure_folder(root, "batches")
    place = root / slot
    done = acquire.copy(primary, src, place, pool=root if work_store else None)
    root = directory(root)
    place = directory(place)
    batch = read_json(local(place, "batch.json"))
    require(batch["plan_sha256"] == dig(canonical(primary)), "wrong batch")
    objects = batch["objects"]
    physical = set(objects.values())
    options = {}
    for request in spec["plan"]["items"]:
        name = request["id"]
        owner = owners[name]
        h = objects[owner["id"]]
        start = request["offset"] - owner["offset"]
        if owner["id"] == name:
            actual = h
        else:
            f = local(root, member(h))
            state = with_meta(f)
            require(state["bytes"] == owner["length"], "owner size")
            part = hashlib.sha256()
            with f.open("rb") as stream:
                require(state == with_meta(stream), "owner changed")
                stream.seek(start)
                left = request["length"]
                while left:
                    block = stream.read(min(1 << 20, left))
                    require(block, "short window")
                    left -= len(block)
                    part.update(block)
                require(state == with_meta(stream), "owner modified")
            actual = part.hexdigest()
        require(actual == request.get("sha256", actual), "window digest mismatch")
        rows[name]["sha256"] = actual
        if actual not in physical:
            choice = (tier(rows[name]), h, start)
            old = options.setdefault(actual, choice)
            require(old[0] == choice[0], "shared window needs a separately resident object")
    windows = {key: [h, start] for key, (_, h, start) in options.items()}
    mapped = dict(schema="galgame.storage.inventory.2", rows=list(rows.values()), windows=windows)
    sources(mapped)
    acquire.publish(place / "capture.json", spec)
    acquire.publish(place / "inventory.json", mapped)
    sizes = {r["sha256"]: r["size"] for r in rows.values()}
    return dict(report, state="sealed", primary_reads=done["payload_reads"],
                objects=len(physical), payload_bytes=sum(sizes[h] for h in physical),
                windows=len(windows), shared_hits=done.get("shared_hits", 0),
                inventory_sha256=file_hash(place / "inventory.json"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec", type=Path)
    ap.add_argument("source", type=Path)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--standalone", action="store_true", help="use an independent single batch directory")
    ap.add_argument("--pin", help="canonical plan_sha256 returned at preview")
    args = ap.parse_args()
    spec = read_json(args.spec)
    require(bool(args.output) == args.apply, "pair --apply and --output")
    if args.apply:
        require(dig(canonical(spec)) == args.pin, "plan changed")
    print(json.dumps(capture(spec, args.source, args.output, work_store=not args.standalone), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
