# GalgameCorpus

一个面向中文、日文视觉小说的个人研究工具集。用可追溯的小样研究人物如何说话、叙事如何分支、演出如何传递信息，再把可验证的观察用于原创写作练习。

**这里可以跑一个没有游戏依赖的实验。** 两位朋友分别选择蓝旗和红旗，之后在同一处碰头。同一句会合对白能否让他们知道另一条路线的事？如果重新开始，旧记忆还应该留着吗？

## 三分钟试用

使用 Python 3.11 以上版本，建议 3.12 以上。在仓库根目录运行。使用标准库，不需要网络、模型、数据库或 API 凭据。

```sh
python -I -S -B -X utf8 scripts/acquire_ranges.py assets/plan.example.json assets/sandbox
python -I -S -B -X utf8 scripts/selftest.py
python -I -S -B -X utf8 scripts/selftest.py --emit-demo demo
python -I -S -B -X utf8 scripts/check_release.py demo --actor friend --at blue1
python -I -S -B -X utf8 scripts/check_release.py demo --actor friend --at red1
python -I -S -B -X utf8 scripts/check_release.py demo --actor friend --at blue3
```

第一条命令只预检架空文本的一小段。第二条检查损坏、错位、越权和中断恢复等反例。第三条会在新路径写入合成交换包，再次演示请改用未占用的目录。最后三次查询应分别读到 `blue`、`red` 和空的事实集合。重点观察同一个人物随路径和时点变化的知识范围。

## 基础建库与研究断点

整理文本与出处后可以先停在基础库。要做研究时再为一部作品的一个版次和一个问题建立任务。按批存下结果，在下一次使用时读取首个未处理的范围。下面的合成测试演示两批材料、草稿、暂停续接、复核和另开一轮，也会验证跨作品回执、旧窗口及损坏记录。

```sh
python -I -S -B -X utf8 scripts/test_research_flow.py
```

`scripts/research_flow.py` 仅提供本地追加式记录。范围从 0 起算，包含开始位置，不含结束位置。批次凭据绑定作品、版本、来源、任务、本轮、范围和行内容。保存时同时核对先前记录的摘要。应用层仍需核验具体证据与引用，保管私有目录并妥善备份。摘要链只能帮助发现不一致，不能单独证明作者身份或防止历史尾部被移除。读取记录不启动模型。

## 同一作品的多个版次

[书目与版次规则](references/edition-shelf.md) 提供一个完全离线的合成例子。把多个发行版合并到同一书目，分别保留每个版次的检索和评价标识。退架的试玩版保留原登记号。主版统计只计一次，避免重复计算正文。关联必须事先核准，工具不会自行匹配相似书名。

```sh
python -I -S -B -X utf8 scripts/test_edition_shelf.py
```

## 按需演出研究

纸船靠岸，又退回水里。把两句叙述合在同一屏，会不会让读者错过转折？[演出研究的交换格式](references/rehearsal-format.md)用这个虚构片段演示选段、原行映射和单因素对照。可独立核验选段与批次是否一致、录像与声音是否缺件、换序复评是否重复计票，以及自由试排是否越过受保护的框。

```sh
python -I -S -B -X utf8 scripts/test_rehearsal.py
python -I -S -B -X utf8 scripts/test_rehearsal_votes.py
```

已有底本无需迁移。只在需要时增加研究旁表。合成示例中没有实际录像、交互播放器或真人判断。试排稿与评价册分别保管，个人偏好不写入作品评分。

## 跨作品查原文

[七字段检索示例](references/concordance.md)用两段独立创作的短对白演示如何同时查中日文原句和上下文。相同的行号可以在不同作品中复用，搜索不会将它们拼成一段对话。只需要 Python 标准库。

```sh
python -I -S -B -X utf8 scripts/test_concordance.py
```

## RPG 任务与人物见闻

两名水手都到过码头，也都看见了渡船。只有一人听完了辨认潮声的说明。如果只看抵达标记，角色卡就可能写入另一人的记忆。

[状态与人物知识](references/rpg.md)给出一个三值条件求值和路线回放示例。分别记录任务状态、实际到访和人物见闻。缺失条件保留未知，回退时按所选路线的历史重算。

```sh
python -I -S -B -X utf8 scripts/test_rpg_trace.py
```

七项合成测试涵盖阈值、非法输入、未知写入、路线切换和相同终态下的不同见闻。模块只读取调用者提供的数据。

## 叙事证据与创作选例

同一声铃被两个检索窗口重复收录，能否证明它响过两次？[叙事证据核对](references/narrative-evidence.md)用虚构的渡船故事区分原始标记、实际访问顺序、单个结果能否独立成立和模型是否指对关键行。包含分支误拼、缺答、越界和重复证据的合成测试。

```sh
python -I -S -B -X utf8 scripts/test_narrative_evidence.py
```

## 分批采集与按需导出

每作独立保存内容，同一作的增量批次可复用已经核对的字节。读本默认包含正文和展示图，配音、图像与研究材料可单独选取。用[存储与按需导出](references/storage.md)里的合成案例检查同一段文字被多次引用、原件离线和重复导出时的行为。

```sh
python -I -S -B -X utf8 scripts/storage_capture.py assets/storage.example.json assets/sandbox
python -I -S -B -X utf8 scripts/test_storage_capture.py
python -I -S -B -X utf8 scripts/test_storage_bundle.py
python -I -S -B -X utf8 scripts/test_storage_plan.py
```

## 研究方法

| 问题 | 入口 |
|---|---|
| 怎样保留原始位置、时间和证据强度 | [保全与迁移](references/preservation.md) |
| 能否用分片文件保留精确位置和多对多译文 | [数据交换契约](references/contract.md) |
| 怎样做增量、回滚与独立恢复 | [处理流程](references/production.md) |
| 如何区分角色、读者、作者和模型的判断 | [人物与评测](references/evaluation.md) |
| 怎样把叙事和演出观察变成自己的创作实验 | [研究与创作](references/research.md) |

## 外部资料的用途

计划将 [TouchGAL 开发者 API](https://developer.touchgal.com/docs/api) 用于个人、非商业的元数据核对。由使用者按需检索少量作品，人工确认名称、别名、制作会社、发售日与条目标识。按需查看公开聚合评分、样本量和补丁元数据，标记译本的语言与版本线索。公开标签不直接证明译文质量。

- 候选接口为 `GET /v1/games/search`、`GET /v1/games/{uniqueId}` 和 `GET /v1/games/{uniqueId}/patches`。默认 SFW。涉及分级作品时只在符合平台规则并明确选择后查询其元数据。
- 初期预计日常 0–30 次请求，集中整理日按最多 100 次规划。使用本地缓存、按需更新、去重和限流，遵守实际获批额度。遇到限流停止本轮请求。离线研究页不携带凭据，不自动请求外部接口。
- 对照 VNDB、Bangumi、ErogameScape、鲲和 Steam 时保留来源、时间、版本、原始量尺及计数。作品级评分只用于选题和创作案例比较。Steam 推荐比例只解释已确认的商店应用与筛选条件。评价不改变原文、词频、译文或人物记忆。

## 公开范围

本仓库从研究工程的核心备份中选取自编脚本、方法说明和虚构样例。仅用自有或获准使用的资料在本地开展研究。仓库不收录游戏本体、真实剧本或音画素材、补丁文件、下载地址、个人评论、平台数据镜像、密钥和私有研究记录。请勿在公开 issue 中粘贴这些内容。请尊重相关作品、数据源及软件各自的使用条件。
