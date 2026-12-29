# 存储与按需导出

## 先选要保留的能力

每部作品有独立的对象目录。同一部作品的不同版次各有一份清单，可引用这部作品内已有的内容。作品或版本之间名字相同、台词相同，仍保留各自的来源、范围与逻辑身份。三个程序只处理本机指定目录，不会扫描游戏、运行游戏、上传或清理现存资料。

| 数据 | 常规用途 | 默认导出 |
| --- | --- | --- |
| `text`、`display` | 正文、索引、阅读入口与展示图，放在同一可用等级 | 随每个选择保留 |
| `media` | 配音、图像、音乐等，按逻辑路径首段区别类别 | 可按类别追加，也可全部追加 |
| `research` | 原创注记、实录、评审等独立证据 | 显式选取 |
| `original` | 首采、原始字节及恢复材料 | 显式选取 |
| `model` | 选定的模型文件及依赖 | 显式选取 |
| `temporary`、`export` | 预检清单中单列的临时件与交付件 | 不进入采集计划或交付对象 |

如某项能力需要其他文件，先登记完整依赖。分层名称不能保证可以独立运行。用户批注、私人历史、模型许可及原件属于不同的授权范围，不要自动合并。

## 用合成样本验证

在仓库根目录执行。使用 Python 3.11 或更高版本，只用标准库。

```sh
python -I -S -B -X utf8 scripts/test_storage_plan.py
python -I -S -B -X utf8 scripts/test_storage_capture.py
python -I -S -B -X utf8 scripts/test_storage_bundle.py
python -I -S -B -X utf8 scripts/storage_capture.py assets/storage.example.json assets/sandbox
```

最后一条只读计划和元数据，返回 `payload_reads=0`。样本的五条逻辑引用共 133 字节，三个首要范围共 109 字节。重复的 18 字节别名和被覆盖的 6 字节小段不用再单独保存。另一个 6 字节展示标签独立于原件，读本留在本地时仍可读取。示例用短日文标签代替展示图。

以下命令适合在 PowerShell 里试验。先确认当前目录下的 `sample-work` 和 `sample-deliveries` 可供本次演练使用。它会创建一份合成作品和一个数据 ZIP。实际采集时应先独立复核计划、来源、授权与预算。

```powershell
$spec = 'assets/storage.example.json'
$preview = python -I -S -B -X utf8 scripts/storage_capture.py $spec assets/sandbox | ConvertFrom-Json
$preview
# 确认上面的计划后再运行下列命令
$batch = python -I -S -B -X utf8 scripts/storage_capture.py $spec assets/sandbox --pin $preview.plan_sha256 --apply --output sample-work | ConvertFrom-Json
$inventory = Join-Path sample-work $batch.inventory
python -I -S -B -X utf8 scripts/storage_bundle.py $inventory sample-work
New-Item -ItemType Directory -Path sample-deliveries
python -I -S -B -X utf8 scripts/storage_bundle.py $inventory sample-work --pin $batch.inventory_sha256 --apply --output sample-deliveries
```

在同一环境重跑最后一行，同一选择会在重新核验后返回 `reused`。加入可选层时可使用 `--role research`、`--role media` 或 `--track voice --track bg`。只允许选择清单内登记的范围。默认阅读选择把重叠的逻辑成员独立还原，保留四个名称与三个不同的对象。每个对象只写一份。ZIP 大小另含索引、文件头和目录，合成样本本身很小，不能据此推算实际压缩率。

## 接入采集和研究

1. 在 `galgame.storage.capture.2` 中嵌入 `galgame.ranges.1` 的原始 `plan`，在 `uses` 按唯一成员 ID 逐一填入 `role` 和相对逻辑 `path`。完整例子见 [storage.example.json](../assets/storage.example.json)。每个版次声明独立的标识，每次计划应明确上限、版本、来源长度、偏移和必要指纹。工作标识和版次使用 1 到 32 个 ASCII 字母、数字、短横线、下划线或中间的点。
2. `storage_capture.py` 先验证原计划所有范围，再消掉同一文件、同一保留等级内完全被覆盖的区间。只按明确请求过的原始字节处理，不扩展范围。部分交叠、不同媒体类别、解码、转码、解压或字节变换要单独记录。多媒体编辑器、渲染、剧本分析等仍由上游适配器完成。
3. 默认把内容放在每作的 `objects/前两位/完整SHA256`，把计划、来源回执和最终 `inventory.json` 放在 `batches/计划摘要前24位/`。多批次可复用同一作品的对象。已知指纹复用时同时检查新输入和常驻对象。不同作品不能共用同一作品目录。`--standalone` 另建独立批次。不要只搬一个批次的清单目录。
4. 只有 `inventory.json` 和独立核对过的指纹都齐全时才接手。已完成的底层批次有可能仍缺上层映射。分类或字节关系有冲突时停下核对，无须改写旧清单。原始目录的存放、可离线的物理对象和导出交付三者分别管理。多个类别引用同一内容时保留全部引用，直到所有在线用途都不再需要才能考虑迁出。
5. `storage_bundle.py` 接受上述清单或六字段列表。列表的每行包含 `work`、`edition`、`role`、`path`、`size`、`sha256`。列表适用于已经整理好的完整对象。清单还可记录 `windows[子摘要] = [父摘要, 偏移]`。每个子段长度来自自身记录，禁止越界、循环或多级嵌套。只从可信清单和指定对象目录读取，不执行数据内命令。
6. 默认预览。生成时校验每条选中内容，再核对完整输出，已有同名文件不同就停。仅存储数据，ZIP 内为 `selection.json` 加按摘要寻址的文件。读者从 `objects[].refs[].path` 找到查询名称，按该对象的 `sha256` 在 `objects/` 读取，核对长度与摘要。需要可执行阅读器时请使用对应版次受信任的独立打包器。

`storage_plan.plan(rows)` 的 `unique_bytes` 仅按完全相同的内容计算。不能把统计上跨作品重复的内容直接视为可释放空间。带区间的批次应查看 `payload_bytes`，它统计这一批依赖的首要对象。实际占用还需计入目录、清单、文件系统分配和共享对象的使用情况。不同批次的引用量不可直接叠加成物理占用。
