"""Offline, append-only research checkpoints bound to one work, source version and task.
No model runners, source acquisition, credential handling or networking.
"""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import stat


class Conflict(ValueError):
    """Invalid scope, out-of-date view, conflicting result or damaged checkpoint."""


def require(yes, message):
    if not yes:
        raise Conflict(message)


def canonical(item):
    return json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(item):
    return hashlib.sha256(canonical(item)).hexdigest()


def trusted(path, directory=True):
    st = path.lstat()
    require(not getattr(st, "st_file_attributes", 0) & 0x400 and
            (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
            "不支持链接、目录跳转或共享写入。")
    return st


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "进度记录含重复字段。")
    return row


def text(value, limit=140):
    require(type(value) is str and len(value) <= limit and "\x00" not in value, "记录内容过长或格式无效。")
    return value.strip()


def count(value, start, stop):
    require(type(value) is int and start <= value <= stop, "范围无效，请核对起止位置。")
    return value


def real_folder(path, make=False):
    if make:
        path.mkdir(exist_ok=True)
    trusted(path)
    require(path.resolve(strict=True) == path, "进度目录存在路径别名。")
    return path


class Journal:
    """One local append stream per work/edition/task. No overwrite and no automatic retry."""

    def __init__(self, base, work, pin, task, length, *, source=None):
        require(type(work) is str and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", work), "作品编号无效。")
        require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "版本指纹无效。")
        require(type(task) is str and re.fullmatch("[a-z][a-z0-9_]{0,31}", task), "任务编号无效。")
        self.base = real_folder(Path(base).absolute())
        self.key = dict(work=work, pin=pin, task=task, length=count(length, 1, 100000000))
        self.epoch = digest([self.key, source])
        self.path = self.base / "research-progress" / digest([work, pin]) / ("task-" + task)
        self.head = None
        self.logs = []
        self.load()

    def directory(self, create):
        node = self.base
        for name in self.path.relative_to(node).parts:
            node = node / name
            try:
                real_folder(node, create)
            except FileNotFoundError:
                if not create:
                    return False
                raise
        return True

    def load(self):
        if not self.directory(False):
            return
        with os.scandir(self.path) as src:
            entries = sorted(e.name for e in src if e.name.endswith(".json"))
        require(len(entries) <= 250000, "进度记录超出本地容量，请分卷。")
        prev = None
        for i, name in enumerate(entries, 1):
            require(name == f"{i:08}.json", "断点历史有缺号，原记录保留。")
            path = self.path / name
            before = trusted(path, False)
            require(before.st_size <= 131072, "单条断点过大。")
            with path.open("rb") as f:
                require(os.path.samestat(os.fstat(f.fileno()), before), "断点文件发生变化。")
                event = json.loads(f.read(131073).decode("utf8"), object_pairs_hook=unique)
            require(type(event) is dict and event.get("schema") == "research.checkpoint.1" and
                    event["index"] == i and event["key"] == self.key and
                    event["previous"] == prev and event["hash"] == digest({k: v for k, v in event.items() if k != "hash"}),
                    "断点链或来源不匹配，已保留原件。")
            self.logs.append(event)
            prev = event["hash"]
        self.head = prev

    @property
    def state(self):
        if not self.logs:
            return None
        value = self.logs[-1]["state"]
        state = dict(value)
        if self.logs[-1]["epoch"] != self.epoch:
            state["state"] = "stale"
        return state

    def expect(self, head):
        require(head == self.head, "进度已变化。刷新后可从最新断点接手。")

    def save(self, action, state, result=None):
        self.directory(True)
        number = len(self.logs) + 1
        out = self.path / f"{number:08}.json"
        event = dict(schema="research.checkpoint.1", index=number, key=self.key, previous=self.head,
                     at=datetime.now(timezone.utc).isoformat(timespec="seconds"), epoch=self.epoch,
                     action=action, state=state, result=result)
        event["hash"] = digest(event)
        raw = canonical(event)
        require(len(raw) <= 131072, "请缩短单次研究记录。")
        temp = self.path / (".draft-" + secrets.token_hex(16))
        with temp.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            if os.name == "nt":
                os.rename(temp, out)
            else:
                os.link(temp, out)
        except FileExistsError as exc:
            raise Conflict("其他窗口已保存该步，请刷新。") from exc
        finally:
            if temp.exists():
                temp.unlink()
        self.logs.append(event)
        self.head = event["hash"]
        return event

    def begin(self, head, start, stop, batch, focus):
        self.expect(head)
        old = self.state
        require(not old or old["state"] in ("accepted", "stale"), "已有未结束任务，请先续接或复核。")
        stop = count(stop, 1, self.key["length"])
        start = count(start, 0, stop - 1)
        size = count(batch, 1, 2000)
        state = dict(state="active", start=start, stop=stop, cursor=start, batch=size,
                     run=secrets.token_hex(12), focus=text(focus, 480), parts=0)
        return self.save("begin", state)

    def transition(self, head, action):
        self.expect(head)
        state = self.state
        require(state and action in ("pause", "resume", "accept"), "没有这项操作。")
        old, new = {"pause": ("active", "paused"), "resume": ("paused", "active"),
                    "accept": ("review", "accepted")}[action]
        require(state["state"] == old, "当前阶段不接受该操作。")
        state["state"] = new
        return self.save(action, state)

    def hold(self, head, draft, details=None):
        self.expect(head)
        state = self.state
        require(state and state["state"] == "active", "请先续接任务。")
        state["draft"] = text(draft, 6000)
        if details is not None:
            state["draftInfo"] = details
        state["state"] = "paused"
        return self.save("draft", state)

    def window(self):
        state = self.state
        require(state and state["state"] in ("paused", "active"), "请先选择有效的未完成任务。")
        begin = state["cursor"]
        return begin, min(begin + state["batch"], state["stop"])

    def ticket(self, rows):
        a, b = self.window()
        require(type(rows) is list and len(rows) == b - a, "批次长度不符。")
        return digest([self.key, self.epoch, self.state["run"], a, b, rows])

    def commit(self, head, rows, ticket, evidence):
        self.expect(head)
        state = self.state
        require(state and state["state"] == "active", "任务没有在进行中，请先续接。")
        require(ticket == self.ticket(rows), "来源、批次或版次已经变化。")
        require(type(evidence) is dict and bool(evidence), "缺少本段的核验证据。")
        a, b = self.window()
        state.pop("draft", None)
        state.pop("draftInfo", None)
        state["cursor"] = b
        state["parts"] += 1
        if b == state["stop"]:
            state["state"] = "review"
        return self.save("commit", state, dict(start=a, stop=b, ticket=ticket, evidence=evidence))
