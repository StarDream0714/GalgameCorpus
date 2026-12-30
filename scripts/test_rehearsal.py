"""A fictional rehearsal. The optional example writes text metadata, never a working player or footage."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy import deepcopy
import hashlib
import json
import tempfile
import unittest

import check_rehearsal as c
import rehearsal_votes as votes


def seal(item, key="digest"):
    item[key] = c.hashed({k: v for k, v in item.items() if k != key})
    return item


def data():
    rows = [dict(scene="lobby", speaker="", ids=["row-"+str(i)], kind="narration", text=value)
            for i, value in enumerate(["纸船靠了岸。", "又退回水里。", "灯灭了。"], 7)]
    rows[0]["ids"].append("line-break")
    spec = [3, "Rehearsal", "review", "Would fewer pauses hide a reversal?"]
    key = dict(work="paper-boat", pin="a"*64, task="rehearsal", length=20)
    epoch = c.hashed([key, ["b"*64, spec, 1]])
    number = "c"*24
    b = dict(work=key["work"], pin=key["pin"], task=key["task"], run=number, first=7, last=9,
             window=c.hashed([key, epoch, number, 6, 9, rows]), scope=dict(length=20, spec=spec),
             source="b"*64, goal="Test a pause.", question=spec[3], reply={}, rules=[], rows=rows,
             schema="yanwai.research.batch.1")
    plan = c.plan(b)
    raw = json.dumps(rows, ensure_ascii=False, indent=1).encode()
    files = dict(lines=dict(path="source.json", role="source", bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    scene = dict(id="bank", route="blue", visit="first", entry="Blue flag chosen",
                 source="lines", method="static", film=None, log=None, durationMs=None, bed=None, bedMs=None,
                 evidence=["Three ordered text entries"], limits="Timing is unknown.",
                 rows=[dict(n=i, refs=r["ids"], sourceHash=c.hashed(r["text"]), lengths=[0, c.units(r["text"])],
                            voiced=None, speech=False, protected=i == 9, inMs=None, outMs=None, stillMs=None)
                       for i, r in enumerate(rows, 7)])
    def trial(key, kind, groups, change):
        return dict(scene="bank", id=key, kind=kind, groups=groups, change=change,
                    question="Is the reversal legible?", prediction="More readers recall the turn.",
                    falsifier="Fewer readers can locate the turn.", alter="Vary one cue only.",
                    caution="Prior exposure can change recall.")
    m = dict(schema=c.FORMAT, work=b["work"], pin=b["pin"], study=c.hashed(["exercise", 1]),
             version="stage-r1", files=files, scenes=[scene],
             provenance=dict(basis="planned", links=[plan["digest"]], limits="Fictional, no gameplay observed."),
             protocol=dict(player=None, scores=c.SCORES[:], order=c.ORDER, missing="skip",
                           baseline="reconstruction", draft="separate"),
             trials=[trial("omit", "text", [[7], [9]], dict(op="omit", drop=[8])),
                     trial("join", "page", [[7, 8], [9]], dict(op="regroup")),
                     trial("wait", "stage", [[7], [8], [9]], dict(op="pause", at=[9], recipe="Wait 700 ms"))])
    return b, plan, seal(m), raw


def emit(folder):
    b, p, m, raw = data()
    folder.mkdir()
    for k, obj in [("selection", p), ("batch", b), ("study", m)]:
        with (folder/(k+".json")).open("xb") as f:
            f.write(json.dumps(obj, ensure_ascii=False, indent=1).encode()+b"\n")
    with (folder/"source.json").open("xb") as f:
        f.write(raw)


class Contract(unittest.TestCase):
    def setUp(self):
        self.b, self.p, self.m, self.raw = data()
        self.err = (ValueError, KeyError, TypeError)

    def test_plan_and_links(self):
        self.b["selection"] = deepcopy(self.p)
        self.assertEqual(c.check_plan(self.p, self.b)["units"], 3)
        self.assertNotIn("纸船", json.dumps(self.p, ensure_ascii=False))
        self.assertEqual(c.check_links(self.m, [self.p]), {"selections":1, "selected":4, "used":4})
        self.b["rows"][1]["text"] += "!"
        with self.assertRaises(ValueError):
            c.plan(self.b)
        bad = deepcopy(self.m)
        bad["scenes"][0]["rows"][0]["refs"][0] = "outside"
        with self.assertRaises(ValueError):
            c.check_links(seal(bad), [self.p])
        for plans in ([], [self.p, self.p]):
            with self.assertRaises(ValueError):
                c.check_links(self.m, plans)

    def test_other_work_task_and_window(self):
        for k, v in [("work","different"), ("pin","f"*64), ("task","beats"), ("first",5), ("run","a"*24)]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                c.plan(dict(self.b, **{k:v}))
        with self.assertRaises(ValueError):
            c.check_plan(seal(dict(self.p, execution="automatic")))
        with self.assertRaises(ValueError):
            c.check_links(self.m, [seal(dict(self.p, work="other"))])

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()/"case"
            emit(root)
            m = c.read_json(root/"study.json")
            self.assertEqual(c.validate(m)[0]["status"], "metadata-only")
            self.assertEqual(c.validate(m, root)[0]["status"], "files-verified")
            with self.assertRaises(ValueError):
                c.read_json(root/"study.json", "0"*64)
            m["files"]["lines"]["path"] = "absent.json"
            self.assertEqual(c.validate(seal(m), root)[0]["missing"], ["lines"])
            (root/"source.json").write_bytes(b"!"*len(self.raw))
            with self.assertRaises(ValueError):
                c.validate(self.m, root)
            (root/"bad.json").write_bytes(b'{"x":"one","x":"two"}')
            with self.assertRaises(ValueError):
                c.read_json(root/"bad.json")

    def test_paths_and_checksum(self):
        for path in ["../secret", "/tmp/x", "C:/other", "x\\a", "x/a:b", "x//y", "CON.txt", "./a", "a."]:
            self.m["files"]["lines"]["path"] = path
            with self.subTest(path=path), self.assertRaises(ValueError):
                c.validate(seal(self.m))
        bad = data()[2]
        bad["work"] = "other"
        with self.assertRaises(ValueError):
            c.validate(bad)

    def test_changed_controls(self):
        for idx, groups in [(0, [[7], [8]]), (0, [[9, 7]]), (1, [[7, 9]]), (1, [[7], [8, 9]]),
                            (1, [[8, 7], [9]]), (1, [[7, 7], [9]]), (2, [[7, 8], [9]])]:
            x = deepcopy(self.m)
            x["trials"][idx]["groups"] = groups
            with self.subTest(groups=groups), self.assertRaises(self.err):
                c.validate(seal(x))
        x = deepcopy(self.m)
        x["trials"][2]["change"]["at"].append(10)
        with self.assertRaises(ValueError):
            c.validate(seal(x))
        x = deepcopy(self.m)
        x["scenes"][0]["rows"][1]["speech"] = True
        with self.assertRaises(ValueError):
            c.validate(seal(x))

    def test_no_fabricated_timing(self):
        s = self.m["scenes"][0]
        s["rows"][0]["inMs"] = 10
        with self.assertRaises(ValueError):
            c.validate(seal(self.m))
        s.update(method="recorded", film="lines", log="lines", durationMs=3000)
        with self.assertRaises(self.err):
            c.validate(seal(self.m))
        for role in ("log", "recording"):
            self.m["files"][role] = dict(path=role+".mock", role=role, bytes=1, sha256=c.hashed(role))
        s.update(film="recording", log="log")
        for i, r in enumerate(s["rows"]):
            r.update(inMs=i*1000, outMs=i*1000+900, stillMs=i*1000+850)
        self.assertEqual(c.validate(seal(self.m))[0]["recordings"], 1)
        s["rows"][1].update(inMs=300)
        with self.assertRaises(ValueError):
            c.validate(seal(self.m))

    def test_voice_donor(self):
        m = self.m
        a = m["scenes"][0]
        b = deepcopy(a)
        b.update(id="other", route="red", visit="second")
        m["scenes"].append(b)
        for s in [a,b]:
            key = "voice-"+s["id"]
            m["files"][key] = dict(path=key+".mock", role="voice", bytes=1, sha256=c.hashed(key))
            s["rows"][-1]["voiced"] = key
        m["trials"][2]["change"] = dict(op="voice", other="other", pairs=[[9,9]])
        self.assertEqual(c.validate(seal(m))[0]["scenes"], 2)
        b["rows"][-1]["sourceHash"] = "e"*64
        with self.assertRaises(ValueError):
            c.validate(seal(m))
        b["rows"][-1]["sourceHash"] = a["rows"][-1]["sourceHash"]
        m["files"]["voice-other"]["sha256"] = m["files"]["voice-bank"]["sha256"]
        with self.assertRaises(ValueError):
            c.validate(seal(m))

    def test_draft_scope(self):
        d = dict(schema="yanwai.rehearsal.draft.1", scene="bank", study=self.m["study"],
                 cut=dict(stage=True, changes={"8":dict(join=True, zh="试写", hold=700)}))
        self.assertEqual(c.audit_draft(self.m,d), dict(pages=2, changes=1, stage=True, eligibleForVote=False))
        for changes in ({"9":{"drop":True}}, {"8":{"join":True},"7":{"drop":True}},
                        {"8":{"hold":44}}, {"1":{"ja":"?"}}, {"07":{"zh":"?"}}, {"7":{"zh":"🌿"*56}},
                        {"7":{"zh":"x"*70},"8":{"ja":"y"*55,"join":True}}, {"7":{"pick":"same"}}):
            d["cut"]["changes"] = changes
            with self.subTest(changes=changes), self.assertRaises(self.err):
                c.audit_draft(self.m,d)
        d["study"] = "b"*64
        with self.assertRaises(ValueError):
            c.audit_draft(self.m,d)

    def test_vote_envelope(self):
        m = self.m
        m["files"]["player"] = dict(path="demo.mock", role="player", bytes=2, sha256=c.hashed("mock"))
        m["protocol"]["player"] = "player"
        seal(m)
        first = votes.order(["omit", "join", "wait"], 7, 0)[0]
        runs = [dict(scores=[1,3,4,5], comment="private", elapsed=5000, pages=p, back=0, replay=0,
                     interrupt=0, manual=p-1, auto=0, missing=[]) for p in ([2,3] if first else [3,2])]
        event = dict(kind="vote", id="1"*32, at=1700000000000, key="omit", seed=7, round=0, first=first,
                     repeat="", lang="both", speed="normal", seen=False, runs=runs, pick="same", note="private")
        envelope = dict(schema="yanwai.stage.diary.1", work=m["work"], pin=m["pin"], study=m["study"], events=[event])
        result = c.audit_diary(m, seal(envelope, "check"))
        self.assertEqual(result["tie"], 1)
        self.assertNotIn("private", str(result))
        event["runs"][0]["missing"] = ["voice"]
        with self.assertRaises(ValueError):
            c.audit_diary(m, seal(envelope, "check"))
        event["pick"] = "skip"
        self.assertEqual(c.audit_diary(m, seal(envelope, "check"))["primary"], 0)
        envelope["events"] = []
        with self.assertRaises(ValueError):
            c.audit_diary(m, envelope)
        with self.assertRaises(ValueError):
            c.audit_diary(m, seal(dict(envelope, pin="b"*64), "check"))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--emit-demo":
        emit(Path(sys.argv[2]))
    else:
        unittest.main()
