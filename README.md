# zoya-lit-flow

**从 Zotero 文库到研究问题：文献对账、综述、背景、证据缺口、开题和基金申请。**

An offline, standard-library Python toolkit for auditing a personal Zotero library and turning a curated project bibliography into traceable evidence, proposal and grant briefs.

[快速体验](#快速体验) · [证据记录与申请示例](references/research_workflow.md) · [Zotero 对账](#zotero-对账) · [Agent Skill](SKILL.md) · [MIT](LICENSE)

## 跟做一次 · Try it once

| 你想练什么？ | 中文 | English |
|---|---|---|
| 把反例写成下一步实验 / Turn a counterexample into a study aim | [开题跟练](docs/proposal.zh.md) | [Proposal exercise](docs/proposal.en.md) |
| 把目标对回评审条款 / Map an aim to a funding criterion | [基金跟练](docs/grant.zh.md) | [Grant exercise](docs/grant.en.md) |

First time? Start with the proposal. The examples are fictional and run locally without Zotero. 终端提示和成品标签为中文，英文跟练把实际提示和英文答案并排列出。

两个入口独立运行。Zotero + Better BibTeX 管书目信息，项目证据表管“哪一页支持什么、哪里有反例、接下来怎么验证”。不需要把文库上传到第三方，也不需要先跑同步脚本。

| 你想回答的问题 | 入口 | 你会得到什么 |
|---|---|---|
| 文库和论文引用一致吗？ | `zotero_audit_and_sync.py` | 个人库差异报告、人工待核清单、可预览的 JS 计划 |
| 哪些研究支持或反对这句话？ | `research.py --mode review` | 带页码或图表定位的证据表，报告数与研究数分开 |
| 研究背景怎么写？ | `--mode background` | 按论断组织的材料，分列支持、反例、间接证据和适用边界 |
| 还缺什么证据？ | `--mode gap` | 研究 × 问题矩阵、分歧、待核全文和补检建议 |
| 怎么把缺口变成开题？ | `--mode proposal` | 缺口 → 目标 → 方法与对照 → 结局与判断规则 → 风险与备选 |
| 基金申请遗漏了什么？ | `--mode grant` | 公告条款 → 目标 → 拟回应 → 资源与理由 → 负责人，缺项标记待补 |

## 交互模式：一步一步问

从上面的跟练任选一条。想查完整字段或批量模式，再翻[详细参考](docs/interactive-tutorial.md)或下载[中文 PDF](docs/interactive-tutorial.pdf)。

在仓库目录运行 `python3 scripts/wizard.py`。不用一次准备完整申请，也不需要启动 Zotero。一次会话核对一个研究问题。

1. 选研究背景、证据缺口、开题或基金申请。输入论断、给谁看、证据范围和项目级 `.bib` 路径。
2. 用引用键逐条选报告；`?关键词` 查找，`list` 看已录入内容，`edit 序号` 可改，`del 序号` 从会话移除。只有摘要就标待核；读过全文才继续问它是不是反例、原文在哪里、适用限制是什么。
3. 开题继续问研究设计、对照、结局与判断规则；基金另问实际征集及其条款、目标和资源依据。没定的基金回应和资源可 `:skip`，标为待补，不补造内容。
4. 先看摘要，输入 `full` 看完整预览，`setup/evidence/plan` 回去改。只有选 `save`、给出新目录、再明确键入 `yes` 才保存 Markdown、证据矩阵 JSON 和项目 JSON。已有目录不覆盖。

`:back` 返回，`:cancel` 退出。确认前不保存草稿；若中途关闭，当前会话内输入不会保留。保存后的 `project.json` 可交给批量入口再生成输出。批量脚本仍支持多个研究问题和不同模式；下面的合成例子是非交互入口。

## 快速体验

Python 3.9+，运行只用标准库；建议使用仍获支持的 Python 版本。在仓库根目录运行：

```bash
python3 scripts/research.py --bib examples/demo.bib --project examples/project.json --mode all --out-dir private/demo
```

打开 `private/demo/gap.md`。模拟问题是“图片缩小后，小目标还能定位准吗？”：

| 问题 | 已编码报告 | 独立研究 ID | 直接支持 | 直接反例 | 间接 | 待核 |
|---|---:|---:|---:|---:|---:|---:|
| Q1 缩图后定位是否仍准确 | 3 | 2 | 1 | 1 | 0 | 0 |
| Q2 全图评分能否预测局部误差 | 1 | 1 | 0 | 0 | 1 | 1 |

Q1 的主报告和补充报告来自同一组图像，不能当作两次独立验证。Q2 还有一份摘要，不能据此宣布整个领域没有证据。例子完全虚构，用于试运行，不可当作论文或基金依据。

`all` 输出五份 Markdown 和一份 `evidence-map.json`；单模式只输出对应文件和 JSON。所有输出目录必须是新路径，重复试跑请改为 `private/demo-2`。

## 用自己的材料

1. 选中一个项目的 Zotero 集合，用 [Better BibTeX](https://retorque.re/zotero-better-bibtex/exporting/auto/) 导出 UTF-8 `.bib`。需要持续更新时勾选 **Keep updated**，不要把导出文件放进公共目录。其他工具的普通 BibTeX 也能用。
2. 从项目书目生成待核表，先写清要验证的论断和检索范围：

```bash
python3 scripts/research.py --bib private/references.bib --init private/project.json \
  --title '研究标题' --claim '要检验的具体论断' --scope '数据库、日期、对象及纳入范围'
```

3. 按[记录规则](references/research_workflow.md)核对原文，把 `pending` 改成相应证据类型。可以让 Agent 先整理、再由研究者逐条核对。

```bash
python3 scripts/research.py --bib private/references.bib --project private/project.json \
  --mode gap --out-dir private/gap-v1
```

CLI 不联网、不读 PDF 内容，也不会从标题猜研究结果。格式检查不等于全文核验、完整检索、偏倚评价或基金合规审查。需要开题或基金模式时再录入目标和真实公告。研究模式不会打开 Zotero 数据库。

**Agent 用法**：将整个项目作为一个技能目录，使用 [SKILL.md](SKILL.md) 作为入口。可以说：“用 zoya-lit-flow 核查这条论断，列出反例、页码和仍需查全文的文献，再把缺口映射到拟做实验。不要改 Zotero。”

## Zotero 对账

先备份。建议在退出 Zotero 后运行；如需测试，先用独立的测试配置。示例只处理个人库，输出包含敏感文件路径：

```bash
python3 scripts/zotero_audit_and_sync.py --zotero-dir "$HOME/Zotero" \
  --bib private/references.bib --root-collection "文献" \
  --inbox-collection "文献/00_待核对" --out-dir private/audit-v1
```

可选：`--pdf-root` 检查根目录和两位数字加下划线的一级目录；`--rules` 读取[分类规则](references/classification_rules_example.json)；`--watchlist-collection` 列出候选标签。`by_pdf_filename` 的 `zotero_key` 表示确认文件归属，`attach_to_key` 表示请求挂接到指定条目；仅提供一个。标签、分类和附件计划不等于已执行。

| 私有输出 | 用途 |
|---|---|
| `00_zotero_audit_report.md`、`audit_data.json` | 个人库、书目和附件差异；`manual_review` 里是重复候选、DOI 建议及模糊命中 |
| `01_missing_from_zotero.bib` | 供人工核对的未匹配书目，保留源记录，导入前检查文件、附件、备注等字段 |
| `02_zotero_update.js` | 可选 [Zotero JavaScript](https://www.zotero.org/support/dev/client_coding/javascript_api) 计划，默认仅预览 |
| `missing_pdfs.csv` | 无 PDF 附件记录的个人库条目；不检查云端文件能否下载 |

### 旧版用户注意

- Python 通过只读连接和 [SQLite 备份 API](https://www.sqlite.org/backup.html) 读取一致快照，不再分别拷贝运行中的 DB、WAL 和 SHM。可能短暂持有读锁。群组库不参与输出；不支持的数据库结构会报错，不会把核查失败当成零批注。
- 不再自动删除疑似重复项、移除原分类、依据同标题补写 DOI、自动标认预印本或在线识别新 PDF。分类采用追加方式。标题、文件名和 citekey 前缀只给出待核线索；MD5 仅用于本地文件比对，不是学术身份或安全认证。
- 如确需写入，在测试库核对后，才把生成的脚本放到 Zotero 的 **Tools → Developer → Run JavaScript**。保持 `DRY_RUN = true` 预览。PDF 导入默认另关，确需导入才开启 `ALLOW_PDF_IMPORTS` 并重新预览。正式文库备份和逐项确认后才考虑改 `DRY_RUN = false`。写入按条保存，可能只完成部分；不要重复执行旧计划。变更可能随 Zotero 同步传播。
- 此工具不是 Zotero 官方产品，不保证自动去重、一致同步或对任一客户端版本的兼容性。官方[集合操作说明](https://www.zotero.org/support/collections_and_tags)区分移出集合与删除文献。

## 开发、隐私与发布

```bash
python3 -m unittest discover -s tests -v
```

测试只造临时 SQLite 和模拟论文；可选 Node.js 用来验证生成的 JS 在模拟对象上的行为。没有真实客户端端到端结果时，不应称为生产验证。 此分支只附 [CI 配置参考](docs/ci-template.yml)，不自动启用远程 Actions。公开提交前看 [发布检查单](references/release.md)。不需要任何 Zotero MCP、API 密钥或付费服务。

MIT © 2026 Zoya。方法与相关开源项目见[设计依据](references/research_workflow.md#设计依据与可参考的项目)。
