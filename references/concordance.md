# 不同作品里的同一个词

两位作者各写了一场夜雨。尝试搜「雨」，检查出处和相邻对白是否留在各自的故事里。示例是两段独立创作，角色、时间和行号都可以重名。

把以下四行保存为 UTF-8 的 `sample.jsonl`。在仓库根目录操作。文本中间有换行时，按 JSON 规则使用转义。

```jsonl
{"scope":"paper-kite/zh/r1","id":"e1","locale":"zh-CN","kind":"dialogue","speaker":"澄","text":"末班车开走了。","scene":"platform"}
{"scope":"night-ferry/ja/r1","id":"e1","locale":"ja-JP","kind":"narration","speaker":null,"text":"灯台が二度、白く光った。","scene":"platform"}
{"scope":"paper-kite/zh/r1","id":"e2","locale":"zh-CN","kind":"dialogue","speaker":"遥","text":"等雨小一点，陪我多站一会儿吧。","scene":"platform"}
{"scope":"night-ferry/ja/r1","id":"e2","locale":"ja-JP","kind":"dialogue","speaker":"澄","text":"雨の匂いがする。船を戻そう。","scene":"platform"}
```

```sh
python -I -S -B -X utf8 scripts/concordance.py sample.jsonl --query zh-CN:雨 --query ja-JP:雨 --context-lines 1 --json
python -I -S -B -X utf8 scripts/concordance.py sample.jsonl --query "zh-CN:雨 陪" --work paper-kite --work empty --kwic-chars 3
python -I -S -B -X utf8 scripts/test_concordance.py
```

第一条命令按查询顺序给出两个结果。中文命中的前一句是站台对白，日文命中的前一句是灯塔叙述。第二条要求两个词同时出现，并报告没有载入的作品 `empty`。末尾的测试用虚构数据复核边界、编码与命令行行为。

## 输入与输出

- 每行仅含所示七项。`scope` 为作品、发行版、修订三段标识。`id` 为可打印的非空 ASCII 标识且不含空格。一个范围内的 ID 不能重复。`locale` 接受 `zh-CN` 和 `ja-JP`。类型、正文和场景须非空。发言人未知时填 `null`。空行、重复键、错类型和未知字段会报错。
- 检索顺序为 NFKC、Unicode 大小写折叠、可选去空白。多个查询词取交集，每个词独立做子串匹配。加 `--ignore-whitespace` 可忽略正文空白。可重复给出 `--query`、`--work`、`--scope`、`--kind`、`--speaker`。用 `--per-work-limit` 和 `--limit` 控制每个查询的作品内上限和总数。
- `matches` 以输入正文的 Unicode 码点标注左闭右开区间。`kwic` 展示第一次匹配两侧的原文。合字或组合字符可能对应多个源字符，源字节偏移由上游记录保存。前后文按相同范围、场景、语种的输入顺序截取。物理顺序不能证明玩家见过相邻文本，跨作共现也不能证明互为译文。
- 返回码 0 表示查询完成，命中数可以为零。输入或参数错误返回 2。缺少请求的作品或范围会在标准错误和 JSON 中列出。检索在内存中进行，资料很多时可按作品分批。
- 这是研究读本的交换投影，保留自己有权使用的原始数据与投影映射。不要将私人语料、模型凭据或本地路径加入公开提交。
