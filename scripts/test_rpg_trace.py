"""合成样本测试（全部虚构）：三值、阈值、门更新、隔离、重复进图、假名单与非法输入。"""
import copy, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rpg_trace import evaluate, replay


def fact(i, t, actors, reviewed=True): return {"id": i, "text": t, "actors": actors, "reviewed": reviewed}


def make_doc():
    shared = fact("shared1", "双线显式访问", ["alice", "bob"])
    north = [
        {"visit": "n_gate", "gate": {"eq": ["hp", 5]}, "set": {"coins": 2}, "facts": [
            fact("n1", "公开证词", ["alice"]), fact("n2", "未审草稿", ["alice"], False),
            fact("n3", "他人秘密", ["bob"]), fact("n4", "假名单", ["alice_2", "alic"])]},
        {"visit": "n_closed", "gate": {"eq": ["hp", 99]}, "set": {"coins": 999, "ghost": "no"},
         "facts": [fact("n5", "关闭门内容", ["alice"])]},
        {"visit": "n_unknown", "gate": {"eq": ["absent", 0]},
         "set": {"coins": 0, "flag": True, "hp": 9, "tier": True, "fresh": "x"},
         "facts": [fact("n6", "未知门内容", ["alice"])]},
        {"visit": "shared_look", "set": {"name": "mira"}, "facts": [shared]}]
    south = [
        {"visit": "shared_look", "gate": {"ge": ["hp", 5]}, "set": {"hp": 6}, "facts": [shared]},
        {"visit": "s_trap", "set": {"hp": 1}, "facts": [fact("s1", "仅限他人", ["carol"])]},
        {"visit": "s_noop"}]
    return {"scope": "虚构演练-霜港",
            "initial": {"hp": 5, "coins": 0, "flag": True, "name": "mira", "tier": 1},
            "routes": {"north": north, "south": south}}


class EvalTests(unittest.TestCase):
    def test_three_valued_and_thresholds(self):
        s = {"flag": True, "n": 3, "word": "b", "nil": None}
        t, f, u = {"eq": ["flag", True]}, {"eq": ["flag", False]}, {"eq": ["absent", 0]}  # 缺键/null 未知
        for e, want in ((True, True), (False, False), ({"all": [t, u]}, None), ({"all": [f, u]}, False),
                        ({"any": [t, u]}, True), ({"any": [f, u]}, None), ({"not": u}, None), ({"not": f}, True),
                        ({"eq": ["nil", 1]}, None), ({"eq": ["missing", 0]}, None)):
            self.assertIs(evaluate(e, s), want)
        for op, rhs, want in (("gt", 3, False), ("gt", 2, True), ("ge", 3, True), ("ge", 4, False),
                              ("lt", 3, False), ("lt", 4, True), ("le", 3, True), ("le", 2, False),
                              ("eq", 3, True), ("ne", 3, False)):
            self.assertIs(evaluate({op: ["n", rhs]}, s), want)
        self.assertIs(evaluate({"lt": ["word", "c"]}, s), True)

    def test_rejects_bad_input_and_keeps_state(self):
        s = {"flag": True, "n": 3, "word": "b"}; before = copy.deepcopy(s)
        for e in ({"eq": ["flag", 1]}, {"eq": ["n", True]}, {"ne": ["flag", 0]}, {"ge": ["flag", 0]}, {"gt": ["word", 1]}):
            with self.assertRaises(TypeError): evaluate(e, s)  # bool/int、跨类型比较拒绝
        for e in (1, None, {}, {"all": []}, {"any": []}, {"all": True}, {"all": [True], "x": 1}, {"gt": ["flag", False]},
                  {"eq": ["k", 1.5]}, {"eq": ["k"]}, {"xor": [True]}):
            with self.assertRaises((TypeError, ValueError)): evaluate(e, s)
        for bad in ({"k": 1.5}, {"k": []}, {1: 2}):
            with self.assertRaises((TypeError, ValueError)): evaluate(True, bad)
        with self.assertRaises(TypeError): evaluate({"all": [False, {"eq": ["flag", 1]}]}, s)  # 短路不吞坏类型
        self.assertEqual(s, before)  # 输入不突变


class ReplayTests(unittest.TestCase):
    def test_shared_flag_distinct_observation(self):
        arrival = {"visit": "pier", "set": {"arrived": True}}
        talk = {"visit": "lesson", "facts": [fact("lesson", "听完辨认潮声的方法", ["sailor"])]}
        join = {"visit": "ford", "gate": {"eq": ["arrived", True]},
                "facts": [fact("ford", "看见两只渡船", ["sailor", "pilot"])]}
        doc = {"scope": "tide/demo/2", "initial": {},
               "routes": {"heard": [arrival, talk, join], "missed": [arrival, join]}}
        a = replay(doc, "heard", 3, "sailor")
        b = replay(doc, "missed", 2, "sailor")
        self.assertEqual(a["state"], b["state"])
        self.assertEqual([x["id"] for x in a["memory"]], ["lesson", "ford"])
        self.assertEqual([x["id"] for x in b["memory"]], ["ford"])
        self.assertEqual(replay(doc, "heard", 3, "pilot")["memory"], b["memory"])
        self.assertEqual(replay(doc, "heard", 1, "sailor")["memory"], [])

    def test_lighthouse_transfer(self):
        # 两条路共用一个起点。回合增长不依赖于点火成功。
        def route(stone):
            return [
                {"visit": "prepare", "set": {"stone": stone}},
                {"visit": "light", "gate": {"all": [
                    {"eq": ["turn", 3]}, {"eq": ["keeper", "tower"]},
                    {"eq": ["stone", True]}]}, "set": {"lit": True},
                 "facts": [fact("saw", "亲见亮灯", ["keeper"])]},
                {"visit": "travel", "set": {"turn": 4, "keeper": "port"}},
                {"visit": "meet", "gate": {"all": [
                    {"eq": ["turn", 4]}, {"eq": ["keeper", "port"]},
                    {"eq": ["child", "port"]}, {"eq": ["lit", True]}]},
                 "facts": [fact("heard", "听说亮灯", ["child"])]}
            ]
        doc = {"scope": "coast/demo/1",
               "initial": {"lit": False, "turn": 3, "keeper": "tower", "child": "port"},
               "routes": {"with": route(True), "lost": route(None), "empty": route(False)}}
        before = copy.deepcopy(doc)
        self.assertEqual(replay(doc, "with", 4, "child")["memory"],
                         [{"visit": "meet", "id": "heard", "text": "听说亮灯"}])
        self.assertEqual(replay(doc, "with", 3, "child")["memory"], [])
        self.assertEqual([f["id"] for f in replay(doc, "with", 4, "keeper")["memory"]], ["saw"])
        for path, expected in (("lost", None), ("empty", False)):
            result = replay(doc, path, 4, "child")
            self.assertEqual(result["memory"], [])
            self.assertIs(result["state"]["lit"], expected)
            self.assertEqual(result["state"]["turn"], 4)
            self.assertIs(result["checks"][-1]["gate"], expected)
        self.assertEqual(doc, before)
        doc["initial"]["child"] = "cave"
        self.assertEqual(replay(doc, "with", 4, "child")["memory"], [])

    def test_gates_unknown_update_and_memory(self):
        doc = make_doc()
        self.assertEqual(replay(doc, "north", 0, "alice"), {"state": doc["initial"], "checks": [], "memory": []})
        r3 = replay(doc, "north", 3, "alice")
        self.assertEqual(r3["checks"], [{"visit": "n_gate", "gate": True}, {"visit": "n_closed", "gate": False},
                                        {"visit": "n_unknown", "gate": None}])
        self.assertEqual(r3["state"], {"hp": None, "coins": None, "flag": True, "name": "mira", "tier": None, "fresh": None})
        self.assertNotIn("ghost", r3["state"])  # false 门不改 state，也不给事实
        # 仅 true 门 + reviewed + 明确名单可见；假名单、未审、他人、未知门均不泄露。
        self.assertEqual(r3["memory"], [{"visit": "n_gate", "id": "n1", "text": "公开证词"}])
        r4 = replay(doc, "north", 4, "alice")
        self.assertIs(r4["checks"][-1]["gate"], True)  # 省略 gate 默认 true
        self.assertEqual([m["id"] for m in r4["memory"]], ["n1", "shared1"])

    def test_isolation_repeat_actors_and_immutability(self):
        doc = make_doc(); before = copy.deepcopy(doc)
        first = replay(doc, "north", 4, "alice"); second = replay(doc, "north", 4, "alice")
        self.assertEqual(first, second)  # 重复进图结果一致且不残留状态
        self.assertIsNot(first["state"], second["state"]); self.assertIsNot(first["state"], doc["initial"])
        south1 = replay(doc, "south", 1, "alice")
        self.assertEqual(south1["state"]["hp"], 6)  # south 从 initial 起步，与 north 隔离
        self.assertEqual([m["id"] for m in south1["memory"]], ["shared1"])  # 显式访问共享点
        self.assertEqual([m["id"] for m in replay(doc, "north", 1, "bob")["memory"]], ["n3"])
        self.assertEqual([m["id"] for m in replay(doc, "south", 2, "carol")["memory"]], ["s1"])
        self.assertEqual(set(first["memory"][0]), {"visit", "id", "text"})
        noop = replay(doc, "south", 3, "alice")
        self.assertEqual(noop["checks"][-1], {"visit": "s_noop", "gate": True})  # 省略字段默认值
        self.assertEqual((noop["state"]["hp"], len(noop["memory"])), (1, 1))
        first["state"]["coins"] = 123; first["memory"].clear()
        self.assertEqual(doc, before)  # 输入文档不突变
        self.assertEqual(replay(doc, "north", 4, "alice"), second)

    def test_validation_rejects_bad_route_step_and_doc(self):
        doc = make_doc()
        for step in (-1, 5, True, "1", 1.0):
            with self.assertRaises((TypeError, ValueError)): replay(doc, "north", step, "alice")
        for args in ((doc, "west", 0, "alice"), (doc, "north", 0, 123)):
            with self.assertRaises((TypeError, ValueError)): replay(*args)
        dup = copy.deepcopy(doc); dup["routes"]["north"].append({"visit": "n_gate"})  # 同路线重名禁止
        with self.assertRaises(ValueError): replay(dup, "north", 0, "alice")
        def bad(mutate):
            d = copy.deepcopy(doc); mutate(d); return d
        cases = (
            bad(lambda d: d["routes"]["north"][0].__setitem__("gate", {"all": []})),
            bad(lambda d: d["routes"]["north"][1].__setitem__("set", {"x": 1.5})),
            bad(lambda d: d["routes"]["north"][0]["facts"][0].__setitem__("actors", "alice")),
            bad(lambda d: d["routes"]["north"][0]["facts"][0].__setitem__("reviewed", 1)),
            bad(lambda d: d.__setitem__("shared", {"facts": []})),  # 禁止全局 shared 入口
            bad(lambda d: d.pop("scope")),
        )
        for item in cases:
            with self.assertRaises((TypeError, ValueError)): replay(item, "north", 0, "alice")


if __name__ == "__main__":
    unittest.main()
