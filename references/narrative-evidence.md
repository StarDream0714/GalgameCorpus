# 查到一段话，怎样确认它是可用的案例

`scripts/narrative_evidence.py` 是一个只依赖 Python 标准库的核对工具。它把检索、叙事顺序和选段评分分开。调用者自己提供经过授权的事件编号、路径和检索结果，程序不读取剧本、访问模型或保存检索历史。

## 两次响铃

夜班渡船先响铃，停一拍，再响铃。午班用的是口哨。两条路径随后都在码头开会。想研究怎样用重复提示音制造期待，第一道问题应当是读到的材料能否还原两次独立响铃。

在仓库根目录运行合成测试。

```sh
python -I -S -B -X utf8 scripts/test_narrative_evidence.py
```

下面的代码可以从 `scripts` 目录运行。

```python
from narrative_evidence import Ledger, PathId, Span

night = PathId("harbor", "r1", "night")
noon = PathId("harbor", "r1", "noon")
history = Ledger({
    night: ["dock", "lantern", "ring", "wait", "ring", "meeting"],
    noon: ["dock", "kite", "whistle", "meeting"],
})
ranked = [
    [Span(night, 0, 3)],
    [Span(night, 2, 4)],
    [Span(night, 4, 6)],
]
trial = history.locate(["ring", "wait", "ring"], ranked)
assert trial.all_rank == 2
assert trial.ordered_rank == 3
assert trial.positions == (2, 3, 4)
assert trial.one_result_rank is None
```

`Span` 使用从零开始、右端不含的区间。最外层按检索名次排列，名次从 1 开始。一项结果可以包含同一历史的前后两段。前两名已经有所有不同的事件名，但它们重叠使用同一次响铃。第三名才补到第二次响铃。将三个窗口合读可以复原顺序，逐窗交给模型却没有一个窗口能独自证明它。

| 字段 | 回答的问题 |
|---|---|
| `first` | 每个标记名最早出现在哪一名。相同名字的两个位置可有相同的首次名次 |
| `all_rank` | 首次见齐所有不同的标记名，允许跨路径，只供排查 |
| `ordered_rank` | 前几名合在一起才能从某一条路径依序读齐。每一步都占用不同的执行位置 |
| `path` 与 `positions` | 对应的一条路径和实际位置。相同名次有多条证明时，取先遇到的路径 |
| `one_result_rank` | 第一项能独立提供同一路径、完整顺序的结果 |

找不到时，相关名次是 `None`。检查会拒绝跨作品或跨版次混用、越界区间和空条件。每个 `PathId.history` 应标识从入口到当前的选择历史，不能只用汇合标签或结局名。如果操作目标要求真正选择某项，建议把 `menu:blue` 和 `picked:blue` 分开记录。是否听见和是否理解也应各自举证。

## 窗口筛选和关键行

`screening` 接收按展示次数记录的四元组。依次给出案例编号、窗口行数、允许的证据行号、模型选的行号。行号从 1 开始。负例使用空的允许列表。模型明确不选用 `0`，服务错误、截断或无法按约定解析用 `None`。

```python
from narrative_evidence import screening

stats = screening([
    ("signal", 4, [3], 2),
    ("signal", 5, [4], 4),
    ("other", 2, [], None),
])
assert stats["tp"] == 2
assert stats["exact"] == 1
assert stats["unique"] == stats["exact_unique"] == 1
assert stats["tn"] == 0 and stats["missing"] == 1
```

同一需求、同一正例在多个窗口重复展示，可以使用相同编号。上下文改变了是否合格时，必须另给编号。同一个编号不允许正负标签冲突。不要把两个问题共用的句子合并为一次成功。

- 对合格窗口作出正向选择计入 `tp`，选错行仍然算选中了该窗。只有落在允许位置才计入 `exact`。越界另记 `outside`。
- 合格但缺答计入端到端的 `fn`。负例缺答不贡献 `tn`。`missing` 单列，比较模型时可以另算所有模型均有效的共同子集。
- `unique`、`detected`、`exact_unique` 是按正例编号去重的数量。重复出现时至少一次命中就算找回，不能据此声称换序稳定。
- 这两个函数不会审定参考答案或计算文本的艺术价值。参考标记应先固定，并保留不确定项、硬负例、额外发现和后续改题。已知证据找回率不能代替整部作品的精确率。

## 从漏选回到改进

先看索引是否覆盖原文，再看证据是否落在模型同一次能读到的范围里。若只找到第二声，可以回到同一条路径向前找发出第一声的事件。若合并后才成立，把两处原文按真实先后一起提供，同时保留省略位置。只有模型确实拿到了充分材料，引用仍然有误，才适合进一步检查它的辨认和解释能力。
