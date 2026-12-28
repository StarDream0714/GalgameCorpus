"""离线 RPG 证据演练库：三值表达式求值与确定性路线回放（纯函数，不改入参）。"""
from operator import eq, ge, gt, le, lt, ne  # 运算符表，禁止 eval

_OPS = {"eq": eq, "ne": ne, "ge": ge, "gt": gt, "le": le, "lt": lt}
_ORD = ("ge", "gt", "le", "lt")
_SCALARS = (int, str, bool, type(None))  # 标量严格区分 bool 与 int
_MISSING = object()  # 区分缺键与显式 null

def _check_map(obj, name):
    if not isinstance(obj, dict): raise TypeError(f"{name} 必须为字典")
    if any(type(k) is not str or type(v) not in _SCALARS for k, v in obj.items()):
        raise TypeError(f"{name} 键值类型非法")

def _check_expr(expr):
    """只校验表达式结构与常量类型，不依赖 state。"""
    if type(expr) is bool: return
    if not isinstance(expr, dict): raise TypeError("表达式必须为 bool 或字典")
    if len(expr) != 1: raise ValueError("表达式必须为单键字典")
    op, arg = next(iter(expr.items()))
    if op in ("all", "any"):
        if not isinstance(arg, list): raise TypeError("all/any 参数必须为列表")
        if not arg: raise ValueError("all/any 不能为空")
        for sub in arg: _check_expr(sub)
    elif op == "not":
        _check_expr(arg)
    elif op in _OPS:
        if not isinstance(arg, list): raise TypeError("比较参数必须为列表")
        if len(arg) != 2: raise ValueError("比较参数必须为 [键, 常量]")
        key, lit = arg
        if type(key) is not str: raise TypeError("比较键必须为字符串")
        if lit is not None and type(lit) not in _SCALARS: raise TypeError("比较常量类型非法")
        if op in _ORD and type(lit) not in (int, str): raise TypeError("顺序比较仅支持 int/str 常量")
    else: raise ValueError("未知表达式操作符")

def _eval(expr, state):
    """在已校验的表达式与状态上求值。"""
    if type(expr) is bool: return expr
    op, arg = next(iter(expr.items()))
    if op == "all":
        vals = [_eval(x, state) for x in arg]  # 全量求值，坏分支不因短路被吞
        return False if False in vals else (None if None in vals else True)
    if op == "any":
        vals = [_eval(x, state) for x in arg]
        return True if True in vals else (None if None in vals else False)
    if op == "not":
        val = _eval(arg, state)
        return None if val is None else not val
    key, lit = arg
    val = state.get(key, _MISSING)  # 无隐式默认零
    if val is _MISSING or val is None or lit is None: return None
    if type(val) is not type(lit): raise TypeError("比较两端类型不一致")
    return _OPS[op](val, lit)

def evaluate(expr, state):
    """求值三值表达式：缺键/null 为 None，类型错误与非法输入拒绝。"""
    _check_map(state, "state")
    _check_expr(expr)
    return _eval(expr, state)

def _check_keys(obj, required, optional, name):
    if not isinstance(obj, dict): raise TypeError(f"{name} 必须为字典")
    if not required <= obj.keys() <= required | optional: raise ValueError(f"{name} 字段缺失或含未知字段")

def _check_fact(f):
    _check_keys(f, {"id", "text", "actors", "reviewed"}, set(), "fact")
    if type(f["id"]) is not str or type(f["text"]) is not str or type(f["reviewed"]) is not bool:
        raise TypeError("fact 的 id/text/reviewed 类型非法")
    if not isinstance(f["actors"], list) or any(type(a) is not str for a in f["actors"]):
        raise TypeError("fact.actors 必须为字符串列表")

def _check_route(visits):
    if not isinstance(visits, list): raise TypeError("路线必须为访问列表")
    seen = set()
    for item in visits:
        _check_keys(item, {"visit"}, {"gate", "set", "facts"}, "visit")
        name = item["visit"]
        if type(name) is not str: raise TypeError("visit 名必须为字符串")
        if name in seen: raise ValueError("同一路线禁止重复 visit 名")
        seen.add(name)
        if "gate" in item: _check_expr(item["gate"])
        if "set" in item: _check_map(item["set"], "set")
        facts = item.get("facts", [])
        if not isinstance(facts, list): raise TypeError("facts 必须为列表")
        for fact in facts: _check_fact(fact)

def _check_doc(doc):
    _check_keys(doc, {"scope", "initial", "routes"}, set(), "doc")
    if type(doc["scope"]) is not str: raise TypeError("scope 必须为字符串")
    _check_map(doc["initial"], "initial")
    routes = doc["routes"]
    if not isinstance(routes, dict): raise TypeError("routes 必须为字典")
    for name, visits in routes.items():
        if type(name) is not str: raise TypeError("路线名必须为字符串")
        _check_route(visits)

def replay(doc, route, step, actor):
    """回放路线前 step 次访问；返回新 state、门记录与可见记忆。"""
    _check_doc(doc)
    if type(route) is not str: raise TypeError("route 必须为字符串")
    if route not in doc["routes"]: raise ValueError("未知路线")
    if type(step) is not int: raise TypeError("step 必须为 int")
    visits = doc["routes"][route]
    if not 0 <= step <= len(visits): raise ValueError("step 越界")
    if type(actor) is not str: raise TypeError("actor 必须为字符串")
    state = dict(doc["initial"])
    checks, memory = [], []
    for item in visits[:step]:
        gate = _eval(item.get("gate", True), state)
        checks.append({"visit": item["visit"], "gate": gate})
        if gate is True:
            state.update(item.get("set", {}))
            for fact in item.get("facts", []):
                if fact["reviewed"] is True and actor in fact["actors"]:
                    memory.append({"visit": item["visit"], "id": fact["id"], "text": fact["text"]})
        elif gate is None:
            for key, value in item.get("set", {}).items():
                old = state.get(key, _MISSING)
                # 同类型同值才不受未知门影响；bool 与 int 不互认。
                if old is _MISSING or type(old) is not type(value) or old != value:
                    state[key] = None
    return {"state": state, "checks": checks, "memory": memory}
