# zoya-lit-flow

[![tests](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml/badge.svg)](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

中文 · [English](README.en.md)

**综述写到后半程，Zotero、本地 PDF 文件夹和 `references.bib` 往往已经对不上了。这个脚本把三处核对一遍，告诉你差在哪，再生成一份可以先预览的 Zotero 更新脚本。**

![左边是三处文献的数量，中间是核对出的差异，右边是执行前的预览日志](docs/overview.png)

这是我自己在用的文献流程。它只有一个 Python 文件，用标准库写成，不用装依赖。你可以在终端里直接运行，也可以装成 skill，让 Claude Code 或 Codex 替你跑。

[先用示例文库试一次](#demo) · [换成自己的文库](#yours) · [交给 AI 助手](#agent) · [全部参数](#options) · [常见问题](#faq)

## 为什么放心让它碰你的文库

- **读的是副本。** 脚本把 `zotero.sqlite` 复制到临时目录再读，Zotero 开着也能跑。
- **改动经过 Zotero 自己的接口。** 更新脚本在 Zotero 里运行，默认只列出打算做什么。你看过日志，把 `DRY_RUN` 改成 `false`，它才会动手。
- **有价值的副本会留下。** 带批注的、带笔记的、手里握着唯一一份 PDF 的，还有题名相同但第一作者不同的，都会列出来等你手动合并。真正执行时，它会在 Zotero 里再查一遍批注、笔记和 PDF。
- **PDF 改过名也认得。** 本地文件按内容（MD5）比对，重新下载或改名都不会被当成新文献。
- **没有 DOI 的中文文献也能对上。** 中文题名直接参与匹配，知网导入的条目不会被误报成“缺失”。
- **更新脚本有测试。** 每次提交都会拿示例文库生成更新脚本，在模拟的 Zotero 里实际执行，检查该删的删了、该留的都在。

<a id="demo"></a>

## 先用示例文库试一次

大约两分钟，全程不会碰你的 Zotero。

**第 1 步　下载仓库**

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git
cd zoya-lit-flow
```

**第 2 步　生成一个示例文库**

```bash
python3 examples/make_demo.py
```

`demo/` 里会出现一个小型 Zotero 文库、一个 PDF 文件夹和一份 `references.bib`。里面的 11 篇论文都是虚构的，故意留了重复、旧预印本和缺失的 DOI。

**第 3 步　核对**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --zotero-dir demo/zotero \
  --bib demo/references.bib \
  --pdf-root demo/pdfs \
  --inbox-collection 文献/00_待核对 \
  --rules demo/rules.json \
  --out-dir demo/out
```

Windows 用户请把命令写成一行，去掉行尾的 `\`，并把 `python3` 换成 `py`。

**第 4 步　打开报告**

用任意编辑器打开 `demo/out/00_zotero_audit_report.md`，你会看到这些结果：

| 报告里写的 | 为什么 |
|---|---|
| Zotero 缺失 2 篇 | `fern2024` 的 PDF 在本地，`grove2025` 哪里都没有 |
| 可清理的重复 1 篇 | `SURVEY02` 没有批注、笔记和 PDF，正式分类里已有同一篇 |
| 重复但受保护 3 篇 | `NOTED001` 带笔记，`HASPDF01` 握着唯一一份 PDF，`SAMENAME` 题名相同但作者不同 |
| 预印本可升级 1 组 | `PREPRINT` 的正式发表版 `JOURNAL1` 躺在别的分类里 |
| 可回填 DOI 1 篇 | `NODOI001` 在 Zotero 里没有 DOI，手稿的 `.bib` 里有 |

看懂这张表，就可以换成自己的文库了。示例生成的 `02_zotero_update.js` 只供阅读，请不要粘进你真实的 Zotero。

<a id="yours"></a>

## 换成自己的文库

**第 1 步　准备三个路径**

| 需要什么 | 在哪里找 |
|---|---|
| Zotero 数据目录 | Zotero 的 设置 → 高级 → 文件和文件夹 → 数据存储位置。通常是 `~/Zotero`，这时可以不写 |
| 手稿的 `references.bib` | 你的 LaTeX 项目，或者 Better BibTeX 自动导出的文件 |
| 本地 PDF 文件夹（可选） | 根目录下的 PDF，以及 `01_综述`、`02_方法` 这种两位数字开头的子文件夹 |

如果希望 PDF 自动挂到对应条目上，把文件名写成 `引用键_任意内容.pdf`，例如 `smith2024_strain_review.pdf`。

**第 2 步　告诉它你的分类叫什么**

脚本默认把 `文献` 当作综述的主分类。你的分类叫别的名字，就用 `--root-collection` 指定。写错也没关系，它会把 Zotero 里现有的顶层分类列给你看。

如果你习惯先把新文献丢进一个“待整理”分类，用 `--inbox-collection` 写出完整路径，比如 `博士论文/待整理`。查重和自动归类只在这个分类里进行。

**第 3 步　运行**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --bib ~/papers/review/references.bib \
  --pdf-root ~/papers/pdfs \
  --root-collection 博士论文 \
  --inbox-collection 博士论文/待整理 \
  --out-dir zotero_sync
```

只想查手稿缺了哪些文献时，留下 `--bib`、`--root-collection` 和 `--out-dir` 就够了。

**第 4 步　先读报告**

| 生成的文件 | 用途 |
|---|---|
| `00_zotero_audit_report.md` | 完整报告，从这里读起 |
| `01_missing_from_zotero.bib` | 手稿引了但 Zotero 没有的条目，可以直接导入 |
| `02_zotero_update.js` | 在 Zotero 里运行的更新脚本 |
| `missing_pdfs.csv` | 还没有 PDF 的条目，方便批量找全文 |
| `audit_data.json` | 同样的结果，给程序读 |

**第 5 步　在 Zotero 里应用**

第一次正式执行前，先退出 Zotero，复制一份数据目录留底。

1. 点 `文件 → 导入`，选 `01_missing_from_zotero.bib`，取消勾选“将导入的分类和条目放入新分类”。
2. 点 `工具 → 开发者 → 执行 JavaScript`，把 `02_zotero_update.js` 的全部内容粘进去，点 **执行**。这一次只显示日志，每一行前面都有 `[DRY]`。
3. 逐行看日志。没问题的话，把开头的 `const DRY_RUN = true;` 改成 `false`，再点一次 **执行**。
4. 重新运行第 3 步的命令，确认差异已经消失。

清理掉的重复条目在 Zotero 回收站里，后悔了可以还原。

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

新开一个会话，换成你的路径说：

```text
用 zoya-lit-flow 核对我的 Zotero。
手稿的 bib 在 [你的 references.bib 路径]，PDF 在 [你的 PDF 文件夹]。
主分类叫 [分类名]，待整理的文献在 [分类路径]。
先给我讲报告里最需要处理的三件事，更新脚本由我自己在 Zotero 里运行。
```

[SKILL.md](SKILL.md) 还写了后续步骤：按学科查新、前后向引文追踪、补全文、核对引文和论断。

<a id="options"></a>

## 全部参数

| 参数 | 默认值 | 作用 |
|---|---|---|
| `--out-dir` | 必填 | 结果写到哪里 |
| `--bib` | 不比对 | 手稿的 `.bib` 文件 |
| `--pdf-root` | 不比对 | 本地 PDF 文件夹 |
| `--zotero-dir` | `~/Zotero` | Zotero 数据目录 |
| `--root-collection` | `文献` | 综述所在的主分类 |
| `--inbox-collection` | 不检查 | 待整理分类的完整路径 |
| `--watchlist-collection` | 不检查 | 候选文献分类，还没进主分类的会打上标签 |
| `--rules` | 不自动归类 | 归类规则，见下 |

### 自动归类

复制 [classification_rules_example.json](references/classification_rules_example.json) 改成自己的规则，用 `--rules` 传进去。脚本先看有没有点名的条目，再从上到下匹配关键词，都没中就放进 `default_collection`。

| 字段 | 写法 |
|---|---|
| `by_bib_key` | 引用键 → 分类路径 |
| `by_zotero_key` | Zotero 条目 key → 分类路径 |
| `by_pdf_filename` | 文件名 → `collection`（放哪里）、`zotero_key`（就是这一条）或 `attach_to_key`（作为补充材料挂上去） |
| `keyword_rules` | 用正则匹配题名、刊名和文献类型 |

<a id="faq"></a>

## 常见问题

**提示 `not found`，然后停了。**
路径写错了。脚本遇到不存在的路径会直接停下，免得给你一份“缺失 0 篇”的假报告。

**几乎所有文献都被算成“库外”。**
`--root-collection` 和你的分类名不一致。看终端里的 Warning，它列出了现有的顶层分类。

**有些 PDF 没被扫到。**
脚本只看根目录和两位数字开头的一级子文件夹。把 `综述` 改名为 `01_综述` 就能扫到。

**它会把我的文献传到网上吗？**
核对脚本不联网。更新脚本导入没有对应条目的 PDF 时，会调用 Zotero 自带的元数据识别，这一步由 Zotero 联网完成。

**能和 Zotero MCP 一起用吗？**
可以。PyPI 上 `zotero-mcp-server` 的 0.18.1 在 2026 年 12 月 10 日被植入恶意代码，0.18.2 的 GitHub 发行包和 Docker 镜像也受影响（[事件分析](https://www.stepsecurity.io/blog/zotero-mcp-server-pypi-compromised)）。装之前先确认版本是 0.18.0。

## 搭配使用的工具

| 环节 | 我用什么 |
|---|---|
| 文献和引用键 | [Zotero](https://www.zotero.org/) + [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) |
| 在自己的 PDF 里按段落搜索 | [ZotPilot](https://github.com/xunhe730/ZotPilot) |
| 前后向引文追踪 | [Filiation](https://github.com/codevector-2003/filiation) |
| 给草稿补引文 | [citation-finder](https://github.com/HuiyuLi-2000/citation-finder) |
| 三处核对与同步 | 本仓库 |

这些工具都是可选的，核对脚本单独就能用。

## 参与改进

发现误报或漏报，请开 [issue](https://github.com/azusa-dom/zoya-lit-flow/issues)，附上报告里相关的那一行就行，不用发整个文库。改代码后运行：

```bash
python3 -m unittest discover -s tests
```

[MIT](LICENSE) © 2026 Zoya
