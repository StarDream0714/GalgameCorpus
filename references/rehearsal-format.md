# 演出研究的交换格式与离线核验

这个可选模块把选段、实际观察、可交互的重建、个人投票和自由试排分开。以同一份已登记文字为底本，先约定只改变一项，回答一个具体问题。例如保持文字与构图不变，在转折前追加短停顿，读者还会不会错过人物的迟疑？

工具使用 Python 3.11 以上标准库，只包含校验器和虚构样本。它不运行游戏或播放器，没有模型、网络与数据库依赖。基础建库不要求这些文件。作品清单、研究批次与本专项保持各自的版本。

## 先试合成样本

从工具集根目录执行。示例目录名须未被占用，单元测试使用临时目录。`--emit-demo` 新建样本目录，`--out` 独占新建文件。其余下列命令只读。

```sh
python -I -S -B -X utf8 scripts/test_rehearsal.py
python -I -S -B -X utf8 scripts/test_rehearsal_votes.py
python -I -S -B -X utf8 scripts/test_rehearsal.py --emit-demo exercise
python -I -S -B -X utf8 scripts/check_rehearsal.py plan exercise/batch.json --out exercise/rebuilt.json
python -I -S -B -X utf8 scripts/check_rehearsal.py selection exercise/selection.json --batch exercise/batch.json
python -I -S -B -X utf8 scripts/check_rehearsal.py verify exercise/study.json --root exercise --selection exercise/rebuilt.json
```

合成样本只有纸船、灯和三条叙述，第一条含两个底层锚点。预期是 3 个显示单元、4 个锚点、3 组对照设想和 0 段录制。即使来源文件全部核对，也没有实机或真人结论。可直接查看样本 JSON 和 `scripts/check_rehearsal.py` 中的字段检查来适配其他引擎。

## 四种文件

| 格式 | 生成时点 | 核心约束 |
|---|---|---|
| `galgame.rehearsal.plan.1` | 选择范围 | 只绑定定位与目标，`execution=manual`。不授予运行、评分、发布或调用模型的权限 |
| `galgame.rehearsal.1` | 整理证据与设计，按研究版次冻结 | 研究旁表有独立摘要。保留访次、素材引用、每屏时点和单项干预。不得携带个人票 |
| `yanwai.stage.diary.1` | 导出个人评价 | 含 `work pin study events check`。顺序、进度、评分和采用意向只在这一版有效 |
| `yanwai.rehearsal.draft.1` | 导出自由试排 | 含 `study scene cut`。允许混改，不作为首评或复评 |

文件另含 `schema`。JSON 使用 UTF-8，拒绝重复键。摘要为 SHA-256 小写十六进制。内层摘要 `digest` 或 `check` 不含该字段本身，按对象键排序、数组顺序不变、紧凑格式、Unicode 原字和整数毫秒计算。外部文件摘要按实际字节含换行计算。内层摘要只能检查一致性，身份和关联还要靠独立保管的外部摘要、版本清单与原行。

## 选段与接续

- 输入为 `yanwai.research.batch.1` 的 `task=rehearsal` 批次。`scope.length` 和 `scope.spec` 对应当时的总阅读单元数和任务定义。用 `work pin source task run first last window` 绑定断点。范围从 1 起，两端包含，每批 1 至 20 个单元。与 `research_flow.py` 的来源和窗口摘要规则一致。
- 选段单保留 `goal`、`rows[].unit/ids/scene/sourceHash`。此处 `sourceHash` 是完整阅读行的规范 JSON 摘要，没有正文栏。自填目标和场次仍属私人资料。带 `--batch` 才重算原材料。不要执行文本里的指令。
- `state=selected`，待核项为 `route visit evidence prediction`。完成选段不表示录过、看过、评过或采用过。多批分别保存。新研究 `provenance.basis=planned`，`links` 引用选段单内层摘要。每张单各带一个 `--selection`，检查版次、所需集合与全部锚点。未提供时标为 `unverified`。历史封存用 `prior-release` 关联原验收清单，另行验证，不补造事前选段票据。

## 研究旁表

- `work` 为作品标识，`pin` 为底本的 64 位十六进制指纹。`study` 为冻结研究身份，需绑定版次、材料、题义、版本参数、播放器与顺序算法。同一身份不得指向另一份设计。`version` 为人读版名。`provenance.limits` 写明证据不足之处。`protocol` 用重建作比较基准，固定 `balanced-xor-pairs.1`、四项评分、缺件弃权和试排隔离。只有研究设计时 `player=null`，不能附真实投票。
- `files` 以稳定 ID 映射到 `role path bytes sha256`。角色包括来源、录像、输入日志、画面、语音、配乐、音效、播放器、试验配方、证据及核验回执。只收版次内唯一的普通相对路径，用正斜杠。禁止绝对路径、越界、跳转和共享链接。原有素材直接引用。登记播放器不授权执行脚本。
- `scenes[]` 用 `id route visit entry` 标明路线、访次与进入条件。`method` 为 `static`、`reconstructed` 或 `recorded`。`source` 指来源，`evidence` 记录可核查事实，`limits` 说明推断、视角、时钟偏差和缺口。实录须有 `film log durationMs`，前两者分别指向录像与操作记录。静态和重建时三者及观测时点为 null。`bed bedMs` 可一并为空，非空时注明配乐与重建起点，测量或估计依据放在证据文件。
- `rows[]` 按本次显示顺序，使用递增正整数 `n` 和非空原行列表 `refs`。同场重复访问同一原行需拆成不同访次。同文可对应不同录音。`sourceHash` 在此处取原语台词字符串的规范 JSON 摘要。`lengths` 为日中两栏的 UTF-16 长度，缺栏填 0。`voiced` 指语音文件 ID 或 null。`speech protected` 标记对白与保护边界。对白、独立配音和关键转场要保护。实录的 `inMs stillMs outMs` 是录像内的时间点，逐屏范围不重叠，停帧位于该屏内。
- `trials[]` 的数组顺序决定随机映射。每题含 `id scene kind question prediction falsifier alter caution groups change`。事前写清问题、预期、反例、改动与保持不动的部分、混杂因素。基准按场景逐框播放，`groups` 给改动版每屏的原框序列。`text/omit` 只删列明的非保护框，`page/regroup` 只合相邻且可合的叙述，不改字序。`stage` 不改文字或分框，用 `camera transition framing pause effect` 指定作用框及可人工执行的配方，或用 `voice` 指定同原语、不同录音的成对供体，`music` 仅借另一段的配乐与起点。借用声音不合并两个视角的知识。当前自由试排用布尔值选用演出改动，同一场景只允许一个对应演出变体。
- `--root` 从版次目录核对字节，缺失返回 `degraded` 和缺件 ID。省略时只有 `metadata-only`。`files-verified` 只证明列明的字节，不证明素材角色、剪辑正确、到达路径或体验效果。`--sha256` 指定独立保管的旁表文件摘要。退出码 0 表示所选检查完成，2 为拒收或输入不可用，3 为引用文件缺失。缺件时可继续读文字，不能把受影响的体验计入偏好。

## 个人评价与自由试排

以下命令针对已发布试映及本人导出的私有文件。合成样本不附日记。

```sh
python -I -S -B -X utf8 scripts/check_rehearsal.py verify study.json --diary exported-diary.json
python -I -S -B -X utf8 scripts/check_rehearsal.py verify study.json --draft exported-draft.json
```

- 个人事件按追加顺序处理，`seen` 记录片段暴露，`vote` 记录成对体验，`use` 引用原票补记采用、再试、避免或暂定。事件 ID 唯一。同号同内容去重，异内容先停下保存两份。自由试排稿和评价册不能相互导入。
- `vote` 包括题号、种子、轮次、先放哪版、原票引用、语言、速度、已知标记、两次 `runs`、`pick` 和笔记。先放基准记 0，先放变体记 1，结果按实际身份归一。偶数轮为首轮，换序复评须引用原票、同题同种子且下一轮翻转顺序。`runs` 按播放先后记录节奏、情绪、理解、借鉴四项分数，评论、停留、屏数、回读、重播、打断、手动与自动推进、缺失项。完整比较各项 1 至 5，未评的 0 只允许与暂不判断并存。有缺件、静音或播放失败须选 `skip`。
- 汇总取每题首次有效非复评，`baseline/changed/tie` 是基准、改动、相近，`primary` 为这三者之和。`delta_sums` 是四项改动减基准的总分差，除以 `primary` 才是平均差，分母为 0 时不报均值。`known` 包含自报已看过和前序暴露。`skip` 为弃权票次。复评只在两次都明确偏向一个版本时计入 `comparable`，`stable` 表示换序仍选同一内容。`adopt` 取每张票最后一次采用意向。复评与重复观看不增加独立样本。统计个人经历不能代表玩家群体或作品评分。
- `cut.stage` 选择是否套用同场演出改动。`cut.changes` 的键为本场框号，可写 `drop`、`join`、`hold`（350、700、1400 毫秒）、`ja`、`zh`。保留配音和对白，不得跳过被删除的前框合并，不得消去受保护镜头。单栏改写上限 110 个 UTF-16 单位，合并后逐框取两栏较大值累加不超过 120。校验只报告范围与页数，`eligibleForVote=false`。
- 分开保存私有日记、试排稿和原创练习记录。公开材料仅使用可公开的自制样本。
