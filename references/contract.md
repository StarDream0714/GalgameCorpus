# 交换契约 1.0

数据可以独立于数据库和应用读回。工具以单个作品版次的有界批次为单位，适合新项目和旧证据迁移。旧恢复包保持其原 schema。从本技能根运行，Python 3.11 以上，不依赖第三方包。

## 先试合成材料

`assets/sandbox/story.txt` 是虚构的三句练习。精确范围依赖原始 UTF-8 字节和换行，复制时不要自动替换行尾。以下命令只预检一个 18 字节片段、运行隔离的临时自测。`--emit-demo` 可选，目标必须是未使用的新路径。

```powershell
python -I -S -B -X utf8 scripts/acquire_ranges.py assets/plan.example.json assets/sandbox
python -I -S -B -X utf8 scripts/selftest.py
python -I -S -B -X utf8 scripts/selftest.py --emit-demo ./example-new
python -I -S -B -X utf8 scripts/check_release.py ./example-new --actor friend --at blue1
python -I -S -B -X utf8 scripts/check_release.py ./example-new --actor friend --at red1
python -I -S -B -X utf8 scripts/check_release.py ./example-new --actor friend --at blue3
```

这三次投影分别只有 blue、只有 red、空。两支进入同一事件，第三次已重置。`selftest.py` 的 `dataset()` 提供全部 13 张表的可执行最小样例。例子中的素材、时钟与回答是合成材料。

## 采集契约 galgame.ranges.1

- 复制 [计划模板](../assets/plan.example.json) 到工程，在适配器确认目录后填写 `batch edition mode scope max_members max_bytes items`。三种 mode 取 `sample full incremental` 其一。ID 使用 ASCII 字母数字开头及点、横杠、下划线，最长 121，末尾不能为点。路径一律使用包内相对路径、正斜杠、无回退且无重解析点。原始包内名用 member 记录，不用它直接生成路径。
- 每一项必有 `id path container_bytes kind member offset length`。偏移相对物理文件起点，单位字节。kind 取 `member container slice index`。按需加 `mtime_ns` 和该范围的 `sha256`，尤其在跨次续读时固定已知摘要。大小与时间相同不能单独证明版本相同。索引读取也要纳入预算，记录重复核验量。本工具只复制计划明示的连续区间，不自动解析目录、解码成员或检查未纳入范围的内容。
- 预检不读来源负载。执行时在命令末尾同时加 `--apply --output <新批次目录>`，父目录须已存在，批次根和来源根不能互相包含。写入不可替换的 `plan.json`、`objects/前两位/摘要`、`receipts/ID.json`。所有项完成后才写 `batch.json`。只允许单写者在独立本地工作目录运行。检查校验器的退出码和最终回执，不能仅凭目录存在认定成功。
- 断点续跑应使用未改的同一计划。回执的条目、来源属性和对象哈希均吻合时才复用。只留下对象时重新按计划读取并比对。未核实中断文件不作为完成依据。错版、冲突或损坏保留原现场并在新批次处理。已有回执默认复核来源元数据及已存对象，不逐字重读原容器。如需再次验证源字节，按授权建立单独的复核批次。
- 计划和回执是采集日志，保存在发布目录外。存储态先保全，再由适配器生成表格。正式全作需逐项对照来源清单、声明的资料层和可恢复物，详见[正式流程](production.md)。

## 发布契约 galgame.release.1

每版根只放 `objects/<摘要前两位>/<64位小写sha256>`、`tables/<表名>/<顺序号>.jsonl` 和一次性生成的 `release.json`。文件按 UTF-8 无 BOM 写，每行一个对象，不允许空行和重复键。分片按名称顺序读取，推荐补零。行和事件文本跨度各最多 4 MiB，清单最多 32 MiB。大媒体存对象，超限时分批或扩展验证器。原始对象名与物理路径分离。

1. 将 [表头模板](../assets/header.example.json) 放在发布目录外。字段 `schema work edition revision mode scope gaps[]`。增量另填 `parent_release_sha256`，指向已独立验证的基线清单。增量包也必须自足，父包缺失不能造成悬空引用。程序检查父摘要格式，基线身份、差异与语义需另核对。
2. 在新目录准备对象、表格。`python -I -S -B -X utf8 scripts/seal_release.py <目录> <表头>` 先预览，核对预计计数和摘要。在通过小样、覆盖表与内容审查后加 `--apply`，首次写入清单并复验。工具自动生成 `objects` 摘要到字节数、`tables` 表到 `[{path,rows,sha256}]` 的映射。留存独立的清单指纹。分片有修订时另出 revision。
3. `python -I -S -B -X utf8 scripts/check_release.py <目录> --manifest-sha256 <另一处保存的摘要>` 核对树、位置、时序、证据和依赖。可加 `--actor 人物ID --at 到访ID` 得到 `galgame.role_view.1`。投影输出仅是已审核事实及其依据，保留的内部 ID 应在给模型前改作局部编号，避免文件名或路线泄题。空结果表示无可投影资料。
4. 只用历史 `kit` 或 ZIP 时运行 `scripts/audit_sample.py <文件或kit>`，ZIP 可加 `--zip-sha256 <独立摘要>`。适用 0.4 至 0.6，限定 4096 项及 2 GiB 解包量，仅核验数据和选定关系。不自动执行包内代码。

## 覆盖与增量复查

- `python -I -S -B -X utf8 scripts/coverage.py <交换包根目录>` 复核已声明提示、已确认目标、歧义、未绑定和未提供提示清单的事件。统计按事件中的每个提示位置，同一事件同名提示共享其候选集。不能由此推断所有资源都已盘点或试听。
- 加 `--playback <播放回执>`，按负载指纹核对已确认声音。回执有 `schema=galgame.playback.1`、`player`、`mode`、`records`。records 以测项 ID 作键，每项有 `payload_sha256 milliseconds started paused`。时长大于零、启动与暂停均为真才计入。它只核对外部实测回执，不自行播放，不证明实际听感、语义归属或原作混音。
- 加 `--plan <计划>` 后按路径、成员名、容器长度、偏移、长度与类型核对。已有摘要相符才计入已核对字节。只有定位相符、缺失、歧义与摘要不同分别报告。配合 `--require-matches`，未能全部按摘要匹配时返回 3，输入或结构错误返回 2。此处的分母来自计划，完整计划需另对照来源目录。
- 加 `--previous <基线交换包>` 后检查同一作品的稳定成员 ID。列出新增、不再列出、存储字节变动、解码变动、定位或读法改变，以及相同记录。增量模式还核对父清单指纹。台词语义、人物可见性与翻译继承仍需逐项复审。ID 不稳定时先建人工核准的对应表。暂未列出不表示从来源消失。

## 表字段

每行必有 `id edition`，ID 在表内唯一。下表写最小契约和推荐细节。引用均为本版 ID。所有跨度为左闭右开，计字节。来源和成员不可为空，其余按用途提供。扩展字段保留原值，未被工具验证的字段另行设计断言。

| 表 | 最小字段和约束 |
|---|---|
| sources | `path bytes index_sha256`，完整容器可加 `sha256`。保留版次与索引范围。无目录裸文件明确指定索引为空并记录空摘要，另核对整件摘要 |
| members | `source name offset length stored scope method`，scope 取 whole、slice、container、index。stored 指存储态对象。可加 decoded、原名字节、序号、片段在原成员中的基准、版本与工具。整个容器和局部不可混淆 |
| actors | `display`。别名、原名、读音、身份揭示分期、同名消歧另存。不要全局替换原姓名 |
| events | `member op span span_sha256 kind raw`，另有 `part speaker speaker_raw codec cues[]`。op 与 span 均相对 decoded，缺省为 stored。op 是指令起点，part 默认 0。kind 取 dialogue、thought、narration、choice、system、control、unknown。后两者 raw 为 null，其他需要严格解码和 codec。记录引擎原始分类、显示文本、控制符、注释来源。复杂拼装按片段存字节和顺序。未支持的编码先保全原件，勿用替换字符通过检查 |
| assets | `member kind span payload_sha256`，此 span 相对存储态成员。层、画布、外壳、声道、采样率与派生对象另列。压缩后需另解码的资源用 derivations 关联 |
| bindings | `event asset cue role status`。status 取 confirmed、candidate、unresolved、ambiguous，已确认需 method，未定可用 null。保留一条提示的多个候选和否决理由 |
| edges | `src dst kind condition support`。support 取 observed、decoded、inferred、unknown，只有未知允许目标为空。采样跨越未保留指令时用 sample_step 并标推断。标记、读写域、条件和入口状态另存 |
| visits | `trace seq epoch event previous edge mode witnesses[]`。按 trace 内 seq 递增。每条新轨迹从 previous 和 edge 为 null 开始。模式 script、runtime、reconstruction，实录还要 recording 对象。重置、读档、遗忘、回退新开 epoch，禁止复用旧 epoch。只有确证保留的经历才能在新阶段重新依据证据签发 |
| claims | `holder at text basis access review evidence[]`，可选 until。access 取 actor、reader、system，后两者 holder 为 null。review 取 approved、pending、rejected。角色已审核项须 reviewer。basis 取 self、heard、seen、reported、recalled、belief。evidence 引用相同 trace 内已发生的到访，角色还需同一 epoch 和见证资格。有效期为 [at,until)。听闻、推断和信念不能自动升级为客观事实 |
| translations | `events[] locale text source_kind status`。draft、aligned、reviewed、rejected，已校需 reviewer。多对多对齐可加组号与译文跨度，未译保留空关系 |
| observations | `visit clock interval_ms mode object`。时间为非负毫秒，mode 继承到访。另存帧、混音、输入日志、时钟误差与关联置信度。不能把重建标为实测 |
| derivations | `output inputs[] tool version recipe_sha256`，输入与输出为对象摘要。参数单独保留，禁止自循环与相互依赖。对完全相同的字节使用身份映射，不制造转换边 |
| evaluations | `at actor model model_revision prompt answer settings_sha256 stop rubric origin`。请求与原答为对象，origin 取 inference、fixture、authored。另存题组、采样、模板、计分、匿名和复核记录。失败保留失败类型和可用原答 |

## 可见性与失效

- `visits.presentation` 可取 primary、recall、recording、reported、dream、unknown。回忆和梦需指定 `experiencer` 并且仅本人为见证人。回忆用 recalled，梦用 belief，转述或录音只作间接信息。无法分类先显式写 unknown，不能用于角色事实。
- 独白的见证者只能为本人。叙述要进入角色视图，只能提取确实可见的物理行为并附 `visibility_note`。系统、控制、选项和未知指令均不直接授予角色知识。证据记录可见不代表其中的所有含义都已知道，按原子事实分条，复核主体、人称、否定、可能性和信息取得时点。
- 某人局部忘记优先用 until 截止相关条目。全局回档按新轨迹重放保留的前史，或从重置后有证据的陈述重新开始。切勿从另一条线无条件继承。条件、见证和陈述内容需要逐项复核。结构校验无法识别所有伪造的见证、语义错误或缺失的章节。
