# zoya-lit-flow

[![tests](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml/badge.svg)](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

中文 · [English](README.en.md)

**综述写到后半程，Zotero、本地 PDF 和 `references.bib` 往往已经对不上，读过的文献也记不清哪一页支持哪句话。这个仓库先帮你把三处文献核对清楚，再把读过的证据整理成综述、研究缺口、开题和基金申请的底稿。**

![左边是三处文献的数量，中间是核对出的差异，右边是执行前的预览日志](docs/overview.png)

这是我自己在用的文献流程。全部用 Python 标准库写成，不用装依赖，核对和整理都在你自己的电脑上完成。你可以在终端里直接运行，也可以装成 skill，让 Claude Code 或 Codex 替你跑。

[先试一次](#demo) · [核对自己的文库](#yours) · [从证据到开题](#evidence) · [交给 AI 助手](#agent) · [全部参数](#options) · [常见问题](#faq)

| 你想知道什么 | 用哪个脚本 | 会得到什么 |
|---|---|---|
| 手稿引的文献，Zotero 里都有吗？ | `zotero_audit_and_sync.py` | 差异报告、缺失条目的 `.bib`、可预览的更新脚本 |
| 哪些研究支持这句话，哪些反对？ | `research.py --mode review` | 带页码和图表位置的证据表 |
| 背景怎么写，还缺什么证据？ | `--mode background`、`--mode gap` | 按论断整理的材料、分歧和待查全文 |
| 缺口怎么变成开题或基金申请？ | `wizard.py`，一次问一个问题 | 目标、对照、判断规则和备选方案；基金模式逐条对回公告 |

## 为什么放心用

- **不删除任何条目。** 疑似重复会列成清单，写明每一份有没有批注、笔记和 PDF，由你在 Zotero 里合并。它也不会移出原来的分类，或替你改 DOI。
- **改动先预览。** 更新脚本在 Zotero 里运行，默认只列出打算做什么。导入 PDF 另有一个开关，默认关闭。
- **拿不准的交给你判断。** 只有题名或文件名对得上的，列进“待核对”，不会自动处理。没有 DOI 的中文文献也在这里，不会被误报成“缺失”。
- **PDF 改过名也认得。** 本地文件按内容（MD5）比对。
- **没读全文就不算证据。** 只看过摘要的文献一律标成待核；同一项研究的主文和补充报告只算一次。
- **每次提交都跑测试。** 示例文库、向导和更新脚本在 macOS、Windows 和 Linux 上自动检查，更新脚本用的是模拟的 Zotero。

<a id="demo"></a>

## 先试一次

两个示例都是虚构的，不会碰你的 Zotero。先下载仓库：

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git
cd zoya-lit-flow
```

Windows 用户请把下面的命令写成一行，去掉行尾的 `\`，并把 `python3` 换成 `py`。

### 核对一个示例文库

**第 1 步　生成示例**

```bash
python3 examples/make_demo.py
```

`demo/` 里会出现一个小型 Zotero 文库、一个 PDF 文件夹和一份 `references.bib`。11 篇论文里故意留了重复、旧预印本和缺失的 DOI。

**第 2 步　核对**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --zotero-dir demo/zotero \
  --bib demo/references.bib \
  --pdf-root demo/pdfs \
  --inbox-collection 文献/00_待核对 \
  --rules demo/rules.json \
  --out-dir demo/out
```

**第 3 步　打开 `demo/out/00_zotero_audit_report.md`**

| 报告里写的 | 为什么 |
|---|---|
| Zotero 缺失 2 篇 | `fern2024` 只有本地 PDF，`grove2025` 哪里都没有 |
| 待核对 3 条书目 | `amber2021` 在 Zotero 里有三份；`dahlia2019` 和 `shili2020` 只有题名对得上 |
| 待核对 1 个 PDF | 文件名写着 `fern2024`，Zotero 里还没有这一篇 |
| 可能重复 4 篇 | `SURVEY02` 是多余的一份；`NOTED001` 带笔记；`HASPDF01` 握着唯一一份 PDF；`SAMENAME` 题名相同，其实是另一位作者的论文 |
| 预印本候选 1 组 | `PREPRINT` 的正式发表版 `JOURNAL1` 躺在别的分类里 |
| DOI 候选 1 篇 | `NODOI001` 在 Zotero 里没有 DOI，手稿的 `.bib` 里有 |

示例生成的 `02_zotero_update.js` 只供阅读，请不要粘进你真实的 Zotero。

### 整理一组示例证据

```bash
python3 scripts/research.py --bib examples/demo.bib --project examples/project.json \
  --mode all --out-dir private/demo
```

打开 `private/demo/gap.md`。示例问的是“图片缩小后，小目标还能定位准吗？”，表里会写：

| 问题 | 已编码报告 | 研究 | 直接支持 | 直接反例 | 间接 | 待核报告 | 判断 |
|---|---:|---:|---:|---:|---:|---:|---|
| Q1 | 3 | 2 | 1 | 1 | 0 | 0 | 直接证据有分歧，需核对条件 |
| Q2 | 1 | 1 | 0 | 0 | 1 | 1 | 只有间接证据；仍有待核报告 |

Q1 有三份报告，其中两份用的是同一批图像，所以只算两项研究。

想自己动手填一遍，从开题练习开始。它带你把一条反例写成能做的实验：

| 练什么 | 中文 | English |
|---|---|---|
| 把反例变成下一步实验 | [开题练习](docs/proposal.zh.md) | [Proposal](docs/proposal.en.md) |
| 把研究目标对回评审条款 | [基金练习](docs/grant.zh.md) | [Grant](docs/grant.en.md) |

<a id="yours"></a>

## 核对自己的文库

**第 1 步　准备三个路径**

| 需要什么 | 在哪里找 |
|---|---|
| Zotero 数据目录 | Zotero 的 设置 → 高级 → 文件和文件夹 → 数据存储位置。通常是 `~/Zotero`，这时可以不写 |
| 手稿的 `references.bib` | 你的 LaTeX 项目，或者 Better BibTeX 自动导出的文件 |
| 本地 PDF 文件夹（可选） | 根目录下的 PDF，以及 `01_综述`、`02_方法` 这种两位数字开头的子文件夹 |

**第 2 步　告诉它你的分类叫什么**

脚本默认把 `文献` 当作综述的主分类。你的分类叫别的名字，就用 `--root-collection` 指定。写错也没关系，它会把 Zotero 里现有的顶层分类列给你看。

如果你习惯先把新文献丢进一个“待整理”分类，用 `--inbox-collection` 写出完整路径，比如 `博士论文/待整理`。可能重复的条目只在这个分类里逐条列出。

**第 3 步　退出 Zotero，运行**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --bib ~/papers/review/references.bib \
  --pdf-root ~/papers/pdfs \
  --root-collection 博士论文 \
  --inbox-collection 博士论文/待整理 \
  --out-dir private/audit-1
```

只想查手稿缺了哪些文献时，留下 `--bib`、`--root-collection` 和 `--out-dir` 就够了。每次运行都要换一个新的 `--out-dir`，旧结果不会被覆盖。

**第 4 步　先读报告**

| 生成的文件 | 用途 |
|---|---|
| `00_zotero_audit_report.md` | 完整报告，从这里读起 |
| `01_missing_from_zotero.bib` | 手稿引了但 Zotero 没有的条目 |
| `02_zotero_update.js` | 在 Zotero 里运行的更新脚本 |
| `missing_pdfs.csv` | 还没有 PDF 的条目，方便批量找全文 |
| `audit_data.json` | 同样的结果，给程序读 |

重复条目、预印本和 DOI 候选，照着报告在 Zotero 里手动处理。

**第 5 步　在 Zotero 里应用**

更新脚本会做三件事：把条目加进对应分类（没有就新建）、给候选文献打标签、按需导入 PDF。它目前只在模拟的 Zotero 里测试过，第一次正式执行前，请先复制一份数据目录留底。

1. 点 `文件 → 导入`，选 `01_missing_from_zotero.bib`，取消勾选“将导入的分类和条目放入新分类”。
2. 点 `工具 → 开发者 → 执行 JavaScript`，把 `02_zotero_update.js` 的全部内容粘进去，点 **执行**。这一次只显示日志，计划中的改动前面都有 `[DRY]`。
3. 需要导入本地 PDF 时，把 `ALLOW_PDF_IMPORTS` 改成 `true`，再预览一次。
4. 逐行看日志。没问题的话，把 `const DRY_RUN = true;` 改成 `false`，再点一次 **执行**。
5. 换一个 `--out-dir` 重新核对。旧的更新脚本不要重复使用。

<a id="evidence"></a>

## 从证据到开题

最省事的办法是跟着向导走，它一次只问一个问题：

```bash
python3 scripts/wizard.py
```

1. 选用途：研究背景、证据缺口、开题或基金申请。写下你要检验的论断。
2. 逐篇录入证据：读到什么程度、支持还是反对、在哪一页、有什么限制。
3. 写下一步：开题会问对照、结局和判断规则；基金还会问公告条款和资源依据，没定的可以留空。
4. 看预览。输入 `save`、给一个新文件夹、再输入 `yes`，才会写文件。

`:back` 返回上一步，`:cancel` 退出且不保存。更细的说明在[详细教程](docs/interactive-tutorial.md)（[PDF](docs/interactive-tutorial.pdf)）。

### 文献比较多时

**第 1 步**　在 Zotero 里右键点项目分类，用 Better BibTeX 导出 `.bib`，再生成一张待填的证据表：

```bash
python3 scripts/research.py --bib private/references.bib --init private/project.json \
  --title '研究标题' --claim '要检验的论断' --scope '数据库、日期和纳入范围'
```

**第 2 步**　按[记录规则](references/research_workflow.md)核对原文，把 `pending` 改成 `supports`、`challenges` 或 `indirect`，填上页码、发现和限制。

**第 3 步**　生成底稿。`--mode` 可以是 `review`、`background`、`gap`、`proposal`、`grant` 或 `all`：

```bash
python3 scripts/research.py --bib private/references.bib --project private/project.json \
  --mode gap --out-dir private/gap-1
```

脚本检查记录是否完整，不会替你读 PDF 或猜结论。`private/` 已写进 `.gitignore`，不会被提交。

<a id="agent"></a>

## 交给 AI 助手

把仓库放进助手的 skill 目录：

```bash
# Claude Code
git clone https://github.com/azusa-dom/zoya-lit-flow.git ~/.claude/skills/zoya-lit-flow
```

```bash
# Codex 等读取 ~/.agents/skills 的助手
git clone https://github.com/azusa-dom/zoya-lit-flow.git ~/.agents/skills/zoya-lit-flow
```

新开一个会话，核对文库可以这样说：

```text
用 zoya-lit-flow 核对我的 Zotero。
手稿的 bib 在 [你的 references.bib 路径]，PDF 在 [你的 PDF 文件夹]。
主分类叫 [分类名]，待整理的文献在 [分类路径]。
先给我讲报告里最需要处理的三件事，更新脚本由我自己在 Zotero 里运行。
```

整理证据可以这样说：

```text
用 zoya-lit-flow 核查这句话：[你的论断]。
列出支持、反例和页码，没读到全文的标成待核。
再把缺口写成一个能做的实验，先给我看预览。
```

### 写完再选「大道至简」

助手先给你看完整初稿，再问一次「保留这版，还是用『大道至简』再精修一版供你比较？」默认保留原稿。选精修后，[`writing-clearly-and-concisely`](https://github.com/obra/the-elements-of-style/tree/main/skills/writing-clearly-and-concisely) 先删套话、换掉虚浮的词，[`academic-humanizer`](https://github.com/AIScientists-Dev/academic-humanizer) 再逐句核对引文、数字和结论的适用范围。你会看到独立的精修稿和待核处，原稿保留。

已有稿件也可以直接说「用 zoya-lit-flow 的大道至简精修这段，保留原文供比较」。这一步由 [AI 助手](SKILL.md) 在对话中完成，终端脚本不调用写作技能。参见[逐句核对示例](references/research_workflow.md#editing)。

<a id="options"></a>

## 全部参数

### `zotero_audit_and_sync.py`

| 参数 | 默认值 | 作用 |
|---|---|---|
| `--out-dir` | 必填 | 结果写到哪里，必须是新文件夹 |
| `--bib` | 不比对 | 手稿的 `.bib` 文件 |
| `--pdf-root` | 不比对 | 本地 PDF 文件夹 |
| `--zotero-dir` | `~/Zotero` | Zotero 数据目录 |
| `--root-collection` | `文献` | 综述所在的主分类 |
| `--inbox-collection` | 不检查 | 待整理分类的完整路径 |
| `--watchlist-collection` | 不检查 | 候选文献分类，还没进主分类的会打上标签 |
| `--rules` | 不自动归类 | 归类规则，见下 |

### 归类规则

复制 [classification_rules_example.json](references/classification_rules_example.json) 改成自己的规则，用 `--rules` 传进去。脚本先看有没有点名的条目，再从上到下匹配关键词，都没中就放进 `default_collection`。

| 字段 | 写法 |
|---|---|
| `by_bib_key` | 引用键 → 分类路径 |
| `by_zotero_key` | Zotero 条目 key → 分类路径 |
| `by_pdf_filename` | 文件名 → `collection`（放哪里），再加 `zotero_key`（就是这一条）或 `attach_to_key`（作为附件挂上去）中的一个 |
| `keyword_rules` | 用正则匹配题名、刊名和文献类型 |

### `research.py`

| 参数 | 作用 |
|---|---|
| `--bib` | 项目的 `.bib` 文件，必填 |
| `--init` | 新建一张待填的证据表，要同时给 `--title`、`--claim` 和 `--scope` |
| `--project` | 已经填好的证据表 |
| `--mode` | 输出哪种底稿，默认 `review` |
| `--out-dir` | 底稿写到哪里，必须是新文件夹 |

<a id="faq"></a>

## 常见问题

**提示 `not found`，然后停了。**
路径写错了。脚本遇到不存在的路径会直接停下，免得给你一份“缺失 0 篇”的假报告。

**等了一分钟，提示 `snapshot timed out`。**
Zotero 正占着数据库。退出 Zotero 再运行。

**提示 `Choose a new --out-dir`。**
这个文件夹已经存在。换个名字，比如 `private/audit-2`。

**提示 `Ambiguous collection paths`。**
Zotero 里有两个同名的同级分类，或者分类名里带了 `/`。改个名字再运行。

**几乎所有文献都被算成“库外”。**
`--root-collection` 和你的分类名不一致。看终端里的 Warning，它列出了现有的顶层分类。

**有些 PDF 没被扫到。**
脚本只看根目录和两位数字开头的一级子文件夹。把 `综述` 改名为 `01_综述` 就能扫到。

**群组文库会一起核对吗？**
只核对个人文库。

**它会把我的文献传到网上吗？**
脚本不联网。更新脚本写入 Zotero 的内容，会随你自己的 Zotero 同步上传。

**我用过旧版，有什么变化？**
旧版会把重复条目移进回收站、补写 DOI、移动分类；现在这些只出现在报告里。旧版生成的更新脚本请不要再用。

**能和 Zotero MCP 一起用吗？**
可以，本仓库不依赖它。PyPI 上 `zotero-mcp-server` 的 0.18.1 在 2026 年 12 月 10 日被植入恶意代码，0.18.2 的 GitHub 发行包和 Docker 镜像也受影响（[事件分析](https://www.stepsecurity.io/blog/zotero-mcp-server-pypi-compromised)）。安装前请看[上游更新记录](https://github.com/54yyyu/zotero-mcp/blob/main/CHANGELOG.md)，避开这两个版本。

## 搭配使用的工具

| 环节 | 我用什么 |
|---|---|
| 文献和引用键 | [Zotero](https://www.zotero.org/) + [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) |
| 在自己的 PDF 里按段落搜索 | [ZotPilot](https://github.com/xunhe730/ZotPilot) |
| 前后向引文追踪 | [Filiation](https://github.com/codevector-2003/filiation) |
| 给草稿补引文 | [citation-finder](https://github.com/HuiyuLi-2000/citation-finder) |
| 核对文库、整理证据 | 本仓库 |

这些工具都是可选的。证据表的设计参考了 Cochrane 手册和证据缺口图等方法，来源写在[设计依据](references/research_workflow.md#设计依据与可参考的项目)里。

## 参与改进

发现误报或漏报，请开 [issue](https://github.com/azusa-dom/zoya-lit-flow/issues)，附上报告里相关的那一行就行，不用发整个文库。改代码后运行：

```bash
python3 -m unittest discover -s tests
```

提交前看一遍[发布检查单](references/release.md)，确认没有带上真实书目或路径。

[MIT](LICENSE) © 2026 Zoya
