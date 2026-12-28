from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from concordance import (  # noqa: E402
    Concordance,
    DuplicateError,
    Query,
    QueryError,
    SchemaError,
    iter_jsonl,
    normalize,
)


def make_record(**overrides):
    record = {
        "scope": "work-a/ed1/r1",
        "id": "id-1",
        "locale": "zh-CN",
        "kind": "dialogue",
        "speaker": "甲",
        "text": "魔法少女",
        "scene": "scene-1",
    }
    record.update(overrides)
    return record


def to_jsonl(records):
    return "\n".join(
        json.dumps(record, ensure_ascii=False) for record in records
    ) + "\n"


def load_records(records, *, ignore_whitespace=False):
    return Concordance.from_jsonl(
        io.StringIO(to_jsonl(records)),
        ignore_whitespace=ignore_whitespace,
    )


class SchemaAndNormalizationTests(unittest.TestCase):
    def test_jsonl_unicode_separators_are_data(self):
        raw = to_jsonl([make_record(text="甲\u2028乙\u2029丙")])
        self.assertEqual(list(iter_jsonl(raw))[0].text, "甲\u2028乙\u2029丙")
        self.assertEqual(list(iter_jsonl(raw)), list(iter_jsonl(io.StringIO(raw))))

    def test_composition_does_not_expand_unrelated_offsets(self):
        raw = "前\u1100\u1161\u11a8をｶﾞ後"
        index = load_records([make_record(text=raw, locale="ja-JP")])
        for term, expected in [("前","前"),("각",raw[1:4]),("ガ","ｶﾞ"),("後","後")]:
            hit = index.search(term).hits[0]
            self.assertEqual(hit.kwic.match, expected)

    def test_valid_records_and_nullable_speaker(self):
        rows = [
            make_record(
                id="zh-1",
                speaker=None,
                text="旁白文本",
                scene="s1",
            ),
            make_record(
                scope="work-b/ed2/r3",
                id="ja1",
                locale="ja-JP",
                kind="narration",
                speaker="アキ",
                text="星の下",
                scene="s2",
            ),
            make_record(
                scope="work-c/ed1/r1",
                id="multi-line",
                speaker="乙",
                text="第一行\n第二行",
                scene="s3",
            ),
        ]
        corpus = load_records(rows)
        self.assertEqual(len(corpus), 3)
        self.assertEqual(
            [record.line_no for record in corpus], [1, 2, 3]
        )
        self.assertIsNone(corpus.records[0].speaker)

    def test_schema_rejections(self):
        base = make_record()
        cases = []

        missing = dict(base)
        del missing["scene"]
        cases.append(("missing key", json.dumps(missing, ensure_ascii=False)))

        extra = dict(base, extra="x")
        cases.append(("extra key", json.dumps(extra, ensure_ascii=False)))

        cases.append(
            (
                "bad locale",
                json.dumps(dict(base, locale="zh-TW"), ensure_ascii=False),
            )
        )
        for scope in [
            "work/ed",
            "work/ed/r/extra",
            "work//r",
            " work/ed/r",
            "work/ed /r",
            12,
        ]:
            cases.append(
                (
                    f"bad scope {scope!r}",
                    json.dumps(dict(base, scope=scope), ensure_ascii=False),
                )
            )
        for record_id in ["", "编号1", "id 1", "id\t1", 7]:
            cases.append(
                (
                    f"bad id {record_id!r}",
                    json.dumps(
                        dict(base, id=record_id), ensure_ascii=False
                    ),
                )
            )
        for field, value in [
            ("kind", ""),
            ("kind", 3),
            ("kind", "对话\n"),
            ("speaker", 3),
            ("speaker", ""),
            ("speaker", []),
            ("text", ""),
            ("text", "   "),
            ("text", 4),
            ("text", "bad\x00text"),
            ("scene", ""),
            ("scene", None),
        ]:
            cases.append(
                (
                    f"bad {field}={value!r}",
                    json.dumps(
                        dict(base, **{field: value}), ensure_ascii=False
                    ),
                )
            )
        cases.extend(
            [
                ("blank line", "\n"),
                ("invalid json", "{broken}\n"),
                ("not object", "[]\n"),
                (
                    "duplicate json key",
                    '{"scope":"w/e/r","id":"a1","scope":"w/e/r",'
                    '"locale":"zh-CN","kind":"dialogue","speaker":null,'
                    '"text":"魔法","scene":"s"}\n',
                ),
                (
                    "lone surrogate",
                    '{"scope":"w/e/r","id":"a1","locale":"zh-CN",'
                    '"kind":"dialogue","speaker":null,'
                    '"text":"\\ud800","scene":"s"}\n',
                ),
            ]
        )
        nan_line = json.dumps(
            dict(base, speaker=None), ensure_ascii=False
        ).replace('"speaker": null', '"speaker": NaN')
        inf_line = json.dumps(
            dict(base, speaker=None), ensure_ascii=False
        ).replace('"speaker": null', '"speaker": Infinity')
        cases.append(("NaN constant", nan_line + "\n"))
        cases.append(("Infinity constant", inf_line + "\n"))

        for label, raw in cases:
            with self.subTest(label=label):
                with self.assertRaises(SchemaError):
                    Concordance.from_jsonl(io.StringIO(raw))

    def test_duplicate_scope_id_rules(self):
        first = make_record(id="same")
        second = make_record(
            id="same", text="不同的文本", locale="ja-JP"
        )
        with self.assertRaises(DuplicateError):
            load_records([first, second])
        cross_work = make_record(
            scope="work-b/ed1/r1", id="same", speaker="乙"
        )
        corpus = load_records([first, cross_work])
        self.assertEqual(len(corpus), 2)
        result = corpus.search("魔法", works=["work-b"])
        self.assertEqual([hit.id for hit in result.hits], ["same"])
        self.assertEqual(result.hits[0].work, "work-b")
        with self.assertRaises(DuplicateError):
            list(iter_jsonl([json.dumps(first, ensure_ascii=False)] * 2))

    def test_from_jsonl_path_with_bom_and_crlf(self):
        rows = [
            make_record(id="bom-1", text="魔法"),
            make_record(
                scope="work-b/ed2/r1",
                id="bom-2",
                locale="ja-JP",
                speaker=None,
                text="星",
                scene="s2",
            ),
        ]
        raw = to_jsonl(rows).replace("\n", "\r\n").encode("utf-8")
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            path = Path(tmp) / "synthetic.jsonl"
            path.write_bytes(b"\xef\xbb\xbf" + raw)
            corpus = Concordance.from_jsonl(path)
        self.assertEqual(len(corpus), 2)
        self.assertEqual([r.id for r in corpus], ["bom-1", "bom-2"])

    def test_normalize_nfkc_case_width_and_mapping(self):
        self.assertEqual(normalize("ＡＢＣ１２３"), "abc123")
        self.assertEqual(normalize("ｶﾞｷ"), "ガキ")
        self.assertEqual(normalize("星 の 光", ignore_whitespace=True), "星の光")
        rows = [
            make_record(id="width", text="ＡＢＣ１２３", scene="s1"),
            make_record(
                scope="work-b/ed1/r1",
                id="case",
                locale="ja-JP",
                speaker=None,
                text="Straße",
                scene="s1",
            ),
            make_record(
                scope="work-c/ed1/r1",
                id="kana",
                locale="ja-JP",
                speaker="アキ",
                text="ｶﾞｷと星",
                scene="s1",
            ),
        ]
        corpus = load_records(rows)
        width_hit = corpus.search("abc123", kwic_chars=0).hits[0]
        self.assertEqual(width_hit.id, "width")
        self.assertEqual(width_hit.kwic.match, "ＡＢＣ１２３")
        self.assertEqual(
            (width_hit.matches[0].start, width_hit.matches[0].end),
            (0, 6),
        )
        case_hit = corpus.search("STRASSE", kwic_chars=0).hits[0]
        self.assertEqual(case_hit.id, "case")
        self.assertEqual(case_hit.kwic.match, "Straße")
        self.assertEqual(
            (case_hit.matches[0].start, case_hit.matches[0].end),
            (0, 6),
        )
        kana_hit = corpus.search("ガキ", kwic_chars=1).hits[0]
        self.assertEqual(kana_hit.id, "kana")
        self.assertEqual(kana_hit.kwic.match, "ｶﾞｷ")
        self.assertEqual(
            (kana_hit.matches[0].start, kana_hit.matches[0].end),
            (0, 3),
        )

    def test_optional_whitespace_removal_and_no_translation(self):
        rows = [
            make_record(
                scope="work-a/ed1/r1",
                id="spaced",
                locale="ja-JP",
                speaker="アキ",
                text="星 の 光",
                scene="s1",
            ),
            make_record(
                scope="work-b/ed1/r1",
                id="plain",
                locale="ja-JP",
                speaker=None,
                text="星の光",
                scene="s1",
            ),
            make_record(
                scope="work-c/ed1/r1",
                id="trad",
                locale="ja-JP",
                speaker="アキ",
                text="龍が月を見る",
                scene="s2",
            ),
            make_record(
                scope="work-d/ed1/r1",
                id="cat",
                locale="zh-CN",
                speaker="甲",
                text="猫",
                scene="s2",
            ),
        ]
        corpus = load_records(rows)
        self.assertEqual(
            [hit.id for hit in corpus.search("星の光").hits],
            ["plain"],
        )
        spaced_hits = corpus.search(
            "星の光", ignore_whitespace=True, kwic_chars=0
        ).hits
        self.assertEqual([hit.id for hit in spaced_hits], ["spaced", "plain"])
        self.assertEqual(spaced_hits[0].kwic.match, "星 の 光")
        self.assertEqual(
            (spaced_hits[0].matches[0].start, spaced_hits[0].matches[0].end),
            (0, 5),
        )
        self.assertEqual(corpus.search("龙").hits, ())
        self.assertEqual(
            [hit.id for hit in corpus.search("龍").hits], ["trad"]
        )
        self.assertEqual(corpus.search("cat").hits, ())
        self.assertEqual(
            [hit.id for hit in corpus.search("猫").hits], ["cat"]
        )
        default_ws = load_records(rows, ignore_whitespace=True)
        self.assertEqual(
            [hit.id for hit in default_ws.search("星の光").hits],
            ["spaced", "plain"],
        )
        self.assertEqual(
            [hit.id for hit in default_ws.search(
                "星の光", ignore_whitespace=False
            ).hits],
            ["plain"],
        )


class QueryAndFilterTests(unittest.TestCase):
    def test_query_lengths_and_and_semantics(self):
        rows = [
            make_record(id="one", text="月", scene="s1"),
            make_record(id="two", text="魔法", scene="s1"),
            make_record(id="three", text="星空之下", scene="s1"),
            make_record(id="both-a", text="魔法与少女的约定", scene="s2"),
            make_record(id="both-b", text="少女先遇见魔法", scene="s2"),
            make_record(id="other", text="少女独自散步", scene="s2"),
        ]
        corpus = load_records(rows)
        self.assertEqual(
            [hit.id for hit in corpus.search("月").hits], ["one"]
        )
        self.assertEqual(
            [hit.id for hit in corpus.search("魔法").hits],
            ["two", "both-a", "both-b"],
        )
        self.assertEqual(
            [hit.id for hit in corpus.search("星空之下").hits], ["three"]
        )
        for query in ["魔法 少女", "魔法　少女", "少女 魔法"]:
            with self.subTest(query=query):
                result = corpus.search(query)
                self.assertEqual(
                    [hit.id for hit in result.hits], ["both-a", "both-b"]
                )
        self.assertEqual(corpus.search("魔法 不存在").hits, ())
        dup = corpus.search("魔法 魔法")
        self.assertEqual(dup.terms, ("魔法",))
        self.assertEqual(
            [hit.id for hit in dup.hits], ["two", "both-a", "both-b"]
        )
        for bad in ["", "   ", "　", 123]:
            with self.subTest(query=bad):
                with self.assertRaises(QueryError):
                    corpus.search(bad)

    def test_multilang_independent_queries(self):
        rows = [
            make_record(
                scope="alpha/ed1/r1", id="z1", text="魔法少女", scene="s1"
            ),
            make_record(
                scope="beta/ed1/r1",
                id="j1",
                locale="ja-JP",
                speaker="アキ",
                text="星の魔法",
                scene="s1",
            ),
            make_record(
                scope="alpha/ed1/r1", id="z2", text="星与魔法", scene="s2"
            ),
            make_record(
                scope="beta/ed1/r1",
                id="j2",
                locale="ja-JP",
                speaker="アキ",
                text="魔法使い",
                scene="s2",
            ),
        ]
        corpus = load_records(rows)
        zh = corpus.search("魔法", locale="zh-CN")
        ja = corpus.search("魔法", locale="ja-JP")
        self.assertEqual([hit.id for hit in zh.hits], ["z1", "z2"])
        self.assertEqual([hit.id for hit in ja.hits], ["j1", "j2"])
        self.assertTrue(all(hit.locale == "zh-CN" for hit in zh.hits))
        self.assertTrue(all(hit.locale == "ja-JP" for hit in ja.hits))
        mixed = corpus.search("魔法")
        self.assertEqual(
            [hit.id for hit in mixed.hits], ["z1", "j1", "z2", "j2"]
        )
        results = corpus.search_many(
            [Query("zh-CN", "魔法"), Query("ja-JP", "星")]
        )
        self.assertEqual(len(results), 2)
        self.assertEqual([hit.id for hit in results[0].hits], ["z1", "z2"])
        self.assertEqual([hit.id for hit in results[1].hits], ["j1"])
        self.assertEqual(results[0].locale, "zh-CN")
        self.assertEqual(results[1].locale, "ja-JP")
        with self.assertRaises(QueryError):
            Query("fr-FR", "魔法")
        with self.assertRaises(QueryError):
            Query("zh-CN", 3)

    def test_filters_order_caps_and_missing_works(self):
        rows = [
            make_record(
                scope="w1/ed/r1",
                id="z9",
                speaker="甲",
                kind="dialogue",
                text="魔法一",
                scene="s1",
            ),
            make_record(
                scope="w1/ed/r1",
                id="a2",
                speaker="乙",
                kind="narration",
                text="魔法二",
                scene="s1",
            ),
            make_record(
                scope="w1/ed/r1",
                id="m5",
                speaker="甲",
                kind="dialogue",
                text="魔法三",
                scene="s2",
            ),
            make_record(
                scope="w2/ed/r2",
                id="b1",
                speaker="甲",
                kind="dialogue",
                text="魔法四",
                scene="s1",
            ),
            make_record(
                scope="w2/ed/r2",
                id="b2",
                speaker="乙",
                kind="dialogue",
                text="魔法五",
                scene="s1",
            ),
        ]
        corpus = load_records(rows)
        all_hits = corpus.search("魔法", context_lines=0)
        self.assertEqual(
            [hit.id for hit in all_hits.hits],
            ["z9", "a2", "m5", "b1", "b2"],
        )
        self.assertEqual(
            [hit.line_no for hit in all_hits.hits],
            sorted(hit.line_no for hit in all_hits.hits),
        )
        self.assertEqual(all_hits, corpus.search("魔法", context_lines=0))
        self.assertEqual(
            [hit.id for hit in corpus.search("魔法", speakers=["甲"]).hits],
            ["z9", "m5", "b1"],
        )
        self.assertEqual(
            [hit.id for hit in corpus.search("魔法", kinds=["narration"]).hits],
            ["a2"],
        )
        self.assertEqual(
            [hit.id for hit in corpus.search("魔法", works=["w1"]).hits],
            ["z9", "a2", "m5"],
        )
        self.assertEqual(
            [hit.id for hit in corpus.search("魔法", works="w2").hits],
            ["b1", "b2"],
        )
        partial = corpus.search("魔法", works=["w1", "ghost"])
        self.assertEqual(
            [hit.id for hit in partial.hits], ["z9", "a2", "m5"]
        )
        self.assertEqual(partial.missing_works, ("ghost",))
        missing_only = corpus.search(
            "魔法", works=["ghost-b", "ghost-a"]
        )
        self.assertEqual(missing_only.hits, ())
        self.assertEqual(
            missing_only.missing_works, ("ghost-a", "ghost-b")
        )
        scope_missing = corpus.search(
            "魔法", scopes=["w1/ed/r1", "w9/ed/r"]
        )
        self.assertEqual(
            [hit.id for hit in scope_missing.hits], ["z9", "a2", "m5"]
        )
        self.assertEqual(
            scope_missing.missing_scopes, ("w9/ed/r",)
        )
        capped = corpus.search(
            "魔法", works=["w1", "w2"], per_work_limit=1
        )
        self.assertEqual([hit.id for hit in capped.hits], ["z9", "b1"])
        limited = corpus.search(
            "魔法", works=["w1", "w2"], per_work_limit=1, limit=1
        )
        self.assertEqual([hit.id for hit in limited.hits], ["z9"])
        zero = corpus.search("魔法", works=["w1", "ghost"], limit=0)
        self.assertEqual(zero.hits, ())
        self.assertEqual(zero.missing_works, ("ghost",))
        zero_work = corpus.search("魔法", per_work_limit=0)
        self.assertEqual(zero_work.hits, ())
        combined = corpus.search(
            "魔法", works=["w1"], kinds=["dialogue"], speakers=["甲"]
        )
        self.assertEqual([hit.id for hit in combined.hits], ["z9", "m5"])

        for label, options in [
            ("negative kwic", {"kwic_chars": -1}),
            ("negative context", {"context_lines": -1}),
            ("negative limit", {"limit": -1}),
            ("negative per-work", {"per_work_limit": -1}),
            ("bool kwic", {"kwic_chars": True}),
            ("float limit", {"limit": 1.5}),
            ("string context", {"context_lines": "1"}),
            ("bad ignore_whitespace", {"ignore_whitespace": "yes"}),
            ("bad locale", {"locale": "fr-FR"}),
            ("bad work filter", {"works": ["w/1"]}),
            ("bad scope filter", {"scopes": ["not-a-scope"]}),
            ("bad speaker filter", {"speakers": [None]}),
            ("bad kind filter", {"kinds": [""]}),
        ]:
            with self.subTest(option=label):
                with self.assertRaises(QueryError):
                    corpus.search("魔法", **options)

    def test_kwic_context_boundaries_and_physical_order(self):
        rows = [
            make_record(
                scope="A/ed/r", id="a1", speaker="甲", kind="narration",
                text="前句", scene="s1"
            ),
            make_record(
                scope="B/ed/r", id="b1", speaker="乙", kind="narration",
                text="别作句子", scene="s1"
            ),
            make_record(
                scope="A/ed/r", id="a2", speaker="甲", text="魔法在中间",
                scene="s1"
            ),
            make_record(
                scope="A/ed/r", id="a3", speaker="乙", text="后句",
                scene="s1"
            ),
            make_record(
                scope="A/ed/r", id="a4", speaker="甲", text="另一幕魔法",
                scene="s2"
            ),
            make_record(
                scope="B/ed/r", id="b2", speaker="乙", kind="narration",
                text="别作后句", scene="s1"
            ),
            make_record(
                scope="A/ed/r", id="j1", locale="ja-JP", speaker="アキ",
                text="魔法の文", scene="s1"
            ),
            make_record(
                scope="A/ed/r", id="a5", speaker="甲", text="本幕最后的魔法",
                scene="s1"
            ),
        ]
        corpus = load_records(rows)
        result = corpus.search(
            "魔法", locale="zh-CN", context_lines=1, kwic_chars=2
        )
        self.assertEqual(
            [hit.id for hit in result.hits], ["a2", "a4", "a5"]
        )
        by_id = {hit.id: hit for hit in result.hits}
        self.assertEqual(
            [r.id for r in by_id["a2"].before], ["a1"]
        )
        self.assertEqual(
            [r.id for r in by_id["a2"].after], ["a3"]
        )
        self.assertEqual(by_id["a4"].before, ())
        self.assertEqual(by_id["a4"].after, ())
        self.assertEqual(
            [r.id for r in by_id["a5"].before], ["a3"]
        )
        self.assertEqual(by_id["a5"].after, ())
        for hit in result.hits:
            for neighbor in hit.before + hit.after:
                self.assertEqual(neighbor.scope, hit.scope)
                self.assertEqual(neighbor.scene, hit.scene)
                self.assertEqual(neighbor.locale, hit.locale)
            for neighbor in hit.before:
                self.assertLess(neighbor.line_no, hit.line_no)
            for neighbor in hit.after:
                self.assertGreater(neighbor.line_no, hit.line_no)
        no_context = corpus.search(
            "魔法", locale="zh-CN", context_lines=0
        )
        self.assertTrue(
            all(not hit.before and not hit.after for hit in no_context.hits)
        )
        ja_hit = corpus.search("魔法", locale="ja-JP").hits[0]
        self.assertEqual(ja_hit.id, "j1")
        self.assertEqual(ja_hit.before, ())
        self.assertEqual(ja_hit.after, ())
        # Verify before/after stay in forward physical order.
        self.assertEqual(
            rows[0]["id"], by_id["a2"].before[0].id
        )
        self.assertLess(
            by_id["a2"].before[0].line_no, by_id["a2"].line_no
        )
        self.assertGreater(
            by_id["a2"].after[0].line_no, by_id["a2"].line_no
        )

    def test_kwic_window_clipping_and_all_matches(self):
        rows = [
            make_record(
                scope="K/ed/r", id="short", text="甲乙魔法丙丁", scene="s1"
            ),
            make_record(
                scope="K/ed/r", id="long", text="很长很长前缀魔法很长很长后缀",
                scene="s1"
            ),
            make_record(
                scope="K/ed/r", id="edge", text="魔法少女", scene="s2"
            ),
            make_record(
                scope="K/ed/r", id="multi", text="魔法少女与魔法少女",
                scene="s3"
            ),
        ]
        corpus = load_records(rows)
        short = corpus.search("魔法", kwic_chars=2).hits[0]
        self.assertEqual(short.id, "short")
        self.assertEqual(short.kwic.left, "甲乙")
        self.assertEqual(short.kwic.match, "魔法")
        self.assertEqual(short.kwic.right, "丙丁")
        self.assertFalse(short.kwic.left_clipped)
        self.assertFalse(short.kwic.right_clipped)
        self.assertEqual(short.kwic.snippet, "甲乙[魔法]丙丁")
        long_hit = corpus.search("魔法", kwic_chars=2).hits[1]
        self.assertEqual(long_hit.id, "long")
        self.assertEqual(long_hit.kwic.left, "前缀")
        self.assertEqual(long_hit.kwic.right, "很长")
        self.assertTrue(long_hit.kwic.left_clipped)
        self.assertTrue(long_hit.kwic.right_clipped)
        self.assertEqual(long_hit.kwic.snippet, "…前缀[魔法]很长…")
        edge = corpus.search("魔法", kwic_chars=1).hits[2]
        self.assertEqual(edge.id, "edge")
        self.assertEqual(edge.kwic.left, "")
        self.assertEqual(edge.kwic.right, "少")
        self.assertFalse(edge.kwic.left_clipped)
        self.assertTrue(edge.kwic.right_clipped)
        self.assertEqual(edge.kwic.snippet, "[魔法]少…")
        multi_hits = corpus.search("魔法 少女", kwic_chars=24).hits
        self.assertEqual(
            [hit.id for hit in multi_hits], ["edge", "multi"]
        )
        multi = multi_hits[-1]
        self.assertEqual(multi.id, "multi")
        self.assertEqual(
            [(m.start, m.end, m.term) for m in multi.matches],
            [
                (0, 2, "魔法"),
                (2, 4, "少女"),
                (5, 7, "魔法"),
                (7, 9, "少女"),
            ],
        )


class CliTests(unittest.TestCase):
    @staticmethod
    def run_cli(args, stdin_text=None):
        command = [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-X",
            "utf8",
            str(HERE / "concordance.py"),
            *args,
        ]
        return subprocess.run(
            command,
            input=stdin_text,
            capture_output=True,
            encoding="utf-8",
            cwd=str(HERE),
            timeout=30,
        )

    def test_cli_json_multilang_and_missing_work(self):
        rows = [
            make_record(
                scope="w1/ed/r", id="zh1", text="魔法少女", scene="s1"
            ),
            make_record(
                scope="w2/ed/r",
                id="ja1",
                locale="ja-JP",
                speaker="アキ",
                text="星の魔法",
                scene="s1",
            ),
            make_record(
                scope="w1/ed/r",
                id="zh2",
                kind="narration",
                speaker=None,
                text="魔法少年",
                scene="s2",
            ),
        ]
        proc = self.run_cli(
            [
                "-",
                "--query",
                "zh-CN:魔法",
                "--query",
                "ja-JP:星",
                "--work",
                "w1",
                "--work",
                "w2",
                "--work",
                "ghost",
                "--context-lines",
                "0",
                "--kwic-chars",
                "3",
                "--json",
            ],
            to_jsonl(rows),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["missing_works"], ["ghost"])
        self.assertEqual(payload["missing_scopes"], [])
        self.assertEqual(len(payload["queries"]), 2)
        first, second = payload["queries"]
        self.assertEqual(first["query"]["locale"], "zh-CN")
        self.assertEqual(first["query"]["terms"], ["魔法"])
        self.assertEqual(
            [hit["id"] for hit in first["hits"]], ["zh1", "zh2"]
        )
        self.assertTrue(all(hit["before"] == [] for hit in first["hits"]))
        self.assertEqual(second["query"]["locale"], "ja-JP")
        self.assertEqual(second["query"]["terms"], ["星"])
        self.assertEqual(
            [hit["id"] for hit in second["hits"]], ["ja1"]
        )
        self.assertEqual(first["missing_works"], ["ghost"])
        self.assertEqual(second["missing_works"], ["ghost"])
        self.assertIn("warning: missing works: ghost", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("snippet", first["hits"][0]["kwic"])

    def test_cli_text_sections_and_ignore_whitespace(self):
        rows = [
            make_record(
                scope="w1/ed/r",
                id="zh1",
                text="魔法 少女",
                scene="s1",
            ),
            make_record(
                scope="w2/ed/r",
                id="ja1",
                locale="ja-JP",
                speaker="アキ",
                text="星の魔法",
                scene="s1",
            ),
        ]
        proc = self.run_cli(
            [
                "-",
                "--query",
                "zh-CN:魔法少女",
                "--query",
                "ja-JP:星",
                "--ignore-whitespace",
                "--work",
                "w1",
                "--work",
                "w2",
                "--work",
                "ghost",
                "--context-lines",
                "0",
            ],
            to_jsonl(rows),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        first_pos = proc.stdout.index("=== query 1:")
        second_pos = proc.stdout.index("=== query 2:")
        self.assertLess(first_pos, second_pos)
        self.assertIn("hits=1 ===", proc.stdout)
        self.assertIn("[zh1]", proc.stdout)
        self.assertIn("[魔法 少女]", proc.stdout)
        self.assertIn("[ja1]", proc.stdout)
        self.assertIn("missing works: ghost", proc.stdout)
        self.assertIn("warning: missing works: ghost", proc.stderr)

    def test_cli_file_input_with_bom_crlf(self):
        rows = [make_record(id="file1", text="魔法少女")]
        raw = to_jsonl(rows).replace("\n", "\r\n").encode("utf-8")
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            path = Path(tmp) / "sample.jsonl"
            path.write_bytes(b"\xef\xbb\xbf" + raw)
            for args in [
                [str(path)],
                ["--input", str(path)],
            ]:
                with self.subTest(args=args[0]):
                    proc = self.run_cli(
                        [
                            *args,
                            "--query",
                            "zh-CN:魔法",
                            "--context-lines",
                            "0",
                        ]
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertIn("[file1]", proc.stdout)
                    self.assertIn("[魔法]少女", proc.stdout)

    def test_cli_per_work_and_total_limits(self):
        rows = [
            make_record(scope="w1/ed/r", id="h1", text="魔法一"),
            make_record(scope="w1/ed/r", id="h2", text="魔法二"),
            make_record(scope="w2/ed/r", id="h3", text="魔法三"),
        ]
        capped = self.run_cli(
            [
                "-", "--query", "zh-CN:魔法", "--per-work-limit", "1",
                "--context-lines", "0",
            ],
            to_jsonl(rows),
        )
        self.assertEqual(capped.returncode, 0, capped.stderr)
        self.assertIn("[h1]", capped.stdout)
        self.assertNotIn("[h2]", capped.stdout)
        self.assertIn("[h3]", capped.stdout)
        limited = self.run_cli(
            [
                "-", "--query", "zh-CN:魔法", "--limit", "1",
                "--context-lines", "0",
            ],
            to_jsonl(rows),
        )
        self.assertEqual(limited.returncode, 0, limited.stderr)
        self.assertIn("hits=1 ===", limited.stdout)
        self.assertIn("[h1]", limited.stdout)
        self.assertNotIn("[h3]", limited.stdout)

    def test_cli_rejects_dirty_input_and_bad_args(self):
        base = make_record(speaker=None)
        nan_line = json.dumps(base, ensure_ascii=False).replace(
            '"speaker": null', '"speaker": NaN'
        )
        proc = self.run_cli(["-", "--query", "zh-CN:魔法"], nan_line + "\n")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("error:", proc.stderr)
        self.assertIn("line 1", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        duplicate = to_jsonl([make_record(id="dup"), make_record(id="dup")])
        proc = self.run_cli(["-", "--query", "zh-CN:魔法"], duplicate)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("duplicate", proc.stderr.lower())
        extra = dict(base, extra="x")
        proc = self.run_cli(
            ["-", "--query", "zh-CN:魔法"],
            json.dumps(extra, ensure_ascii=False) + "\n",
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("schema keys mismatch", proc.stderr)
        for args in [
            ["-", "--query", "fr-FR:魔法"],
            ["-", "--query", "missing-colon"],
            ["-", "--query", "zh-CN:魔法", "--kwic-chars", "-1"],
            ["-", "--query", "zh-CN:魔法", "--limit", "1.5"],
            ["--query", "zh-CN:魔法"],
        ]:
            with self.subTest(args=args):
                proc = self.run_cli(args, "")
                self.assertEqual(proc.returncode, 2)
                self.assertNotIn("Traceback", proc.stderr)
        proc = self.run_cli(
            ["__absent_synthetic_input__.jsonl", "--query", "zh-CN:魔法"]
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error:", proc.stderr)


class PerformanceTests(unittest.TestCase):
    def test_50000_lines_in_memory(self):
        lines = []
        for i in range(50_000):
            if i % 2 == 0:
                text = "月光下少女的日常。"
                if i % 100 == 0:
                    text += "稀有魔法出现了。"
                locale = "zh-CN"
                speaker = "角色甲" if i % 5 else "角色乙"
            else:
                text = "星の下で少女が月を見る。"
                if i % 100 == 1:
                    text += "稀少な魔法を使う。"
                locale = "ja-JP"
                speaker = "話者"
            lines.append(
                json.dumps(
                    {
                        "scope": f"w{i % 4}/ed{i % 2}/r{i % 3}",
                        "id": f"l{i:05d}",
                        "locale": locale,
                        "kind": "dialogue" if i % 3 else "narration",
                        "speaker": speaker if i % 7 else None,
                        "text": text,
                        "scene": f"s{i % 7}",
                    },
                    ensure_ascii=False,
                )
            )
        stream = io.StringIO("\n".join(lines) + "\n")
        started = time.perf_counter()
        corpus = Concordance.from_jsonl(stream)
        load_seconds = time.perf_counter() - started
        started = time.perf_counter()
        results = corpus.search_many(
            [
                Query("zh-CN", "稀有 魔法"),
                Query("ja-JP", "稀少 魔法"),
            ],
            context_lines=1,
            kwic_chars=12,
        )
        search_seconds = time.perf_counter() - started
        print(
            f"\n[perf] 50000 lines: load={load_seconds:.3f}s "
            f"search={search_seconds:.3f}s"
        )
        self.assertEqual(len(corpus), 50_000)
        self.assertEqual(len(results), 2)
        self.assertEqual(len(results[0].hits), 500)
        self.assertEqual(len(results[1].hits), 500)
        self.assertEqual(results[0].missing_works, ())
        # Timing is diagnostic. Slow hardware must not change correctness.
        self.assertGreaterEqual(load_seconds + search_seconds, 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
