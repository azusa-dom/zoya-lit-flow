---
name: zoya-lit-flow
description: >-
  Zoya's end-to-end literature library management, citation supplementation,
  deduplication, and Zotero sync workflow combining Zotero + Better BibTeX,
  ZotPilot/Zotero MCP, scientific literature search/snowballing/verification skills,
  and safe Zotero update scripts. Use when the user asks to run zoya-lit-flow,
  audit or clean up a Zotero library, sync references.bib with Zotero, chase
  missing citations, or update Zotero collections and metadata.
---

# Zoya's Literature Workflow (`zoya-lit-flow`)

Zoya 专属的文献库管理、查找补充、引文核验与 Zotero 安全同步标准工作流。将整个文献生命周期固化为四层无冲突闭环，确保 **Zotero 始终是唯一真值源（Single Source of Truth）**，绝不直接破坏性修改 `zotero.sqlite`。

## 架构总览（四层无冲突组合）

| 层级 | 核心组件 | 职责 |
|---|---|---|
| **1. 底座层** | Zotero + Better BibTeX | 唯一文献/PDF 真值源，稳定 citekey 与自动同步 `.bib` |
| **2. AI 读写与检索层** | `ZotPilot`（段落语义检索）或 Zotero 端 `zotero-mcp-plugin` / 安全版 `54yyyu/zotero-mcp==0.18.0` | 本地 PDF 段落级语义回查、按 DOI/BibTeX 入库与打标签 |
| **3. 检索与雪球补漏层** | 科学文献检索 Skill（PubMed / Europe PMC / OpenAlex / arXiv / bioRxiv）+ `scholarly.py` + 可选 `filiation` | 分学科查新、前后向引文追踪（snowball）、OA 全文查找与批量下载 |
| **4. 补引、核验与同步层** | `citation-checker` + `check_claims.py` + 可选 `citation-finder` + 本仓库 `zotero_audit_and_sync.py` | 草稿缺口补引、防幻觉核对、Zotero ↔ `references.bib` 差异审计与安全同步更新 |

> [!CAUTION]
> **安全与数据完整性红线**
> 1. **禁止直接写 `~/Zotero/zotero.sqlite`**：Zotero 运行中或开启云同步时直接改 SQLite 会导致锁库或破坏同步版本。所有写入必须经由 **Zotero 官方 JS 控制台脚本**、**Zotero Web API（`pyzotero`）** 或 **受信任的 Zotero MCP 插件**。
> 2. **`54yyyu/zotero-mcp` 版本红线**：PyPI `zotero-mcp-server` 的 **`0.18.1`** 在 2026-12-10 被植入恶意代码，**`0.18.2`** 的 GitHub 发行包和 Docker 镜像同样受影响。如需使用，仅锁定经审计的 `0.18.0` 或官方确认安全的新版本；优先使用 Zotero 端插件 `zotero-mcp-plugin` 或 `xunhe730/ZotPilot`。
> 3. **副本保护原则**：去重或清理副本前必须检查 PDF 批注数（`ann_count`）、笔记数（`note_count`）和 PDF。含批注或笔记、握有唯一 PDF、题名相同但第一作者不同的副本会进入 `inbox_protected`，交给用户手动合并，严禁自动删除。

---

## 标准调用流程（按需跳步）

脚本是本 SKILL.md 所在目录下的 `scripts/zotero_audit_and_sync.py`，下文用 `<skill目录>` 指代。用户第一次使用、想先看效果时，运行 `python3 <skill目录>/examples/make_demo.py <空文件夹>` 生成虚构的示例文库再审计。

### 阶段 A：环境与插件健康检查（首次或异常时跑）

1. 检查 Zotero 插件管理器，确保 **Better BibTeX** 已启用；如需插件端 MCP，启用 **Zotero MCP Plugin**。
2. 如需段落级语义检索，安装并索引 `ZotPilot`：
   ```bash
   git clone https://github.com/xunhe730/ZotPilot.git ~/tools/ZotPilot
   uv tool install ~/tools/ZotPilot
   zotpilot setup && zotpilot index
   ```
3. 如需可视化引文图谱查漏，可安装 `codevector-2003/filiation`（`fil` CLI）对本地 Zotero 只读建图。

### 阶段 B：一键审计 Zotero 文库并与项目 `.bib` 对齐（最常用）

运行本 Skill 自带的零依赖 Python 审计脚本（只读拷贝快照，不锁库）：

```bash
python3 "<skill目录>/scripts/zotero_audit_and_sync.py" \
  --bib "<项目目录>/references.bib" \
  --pdf-root "<本地最新PDF文献目录>" \
  --root-collection "文献" \
  --inbox-collection "文献/00_待核对" \
  --out-dir "<项目目录>/zotero_sync"
```

可选参数：
- `--pdf-root "<本地PDF目录>"`：以本地最新整理好的编号目录（如 `01_xxx/`–`12_xxx/`）为准，对比 MD5 找出 Zotero 缺失的 PDF 与目录不一致条目，并在 `02_zotero_update.js` 中自动挂接/导入本地 PDF。
- `--watchlist-collection "<候选/追踪集合路径>"`：排查尚未进入主目录的候选文献并自动打标。
- `--rules "<classification_rules.json>"`：自定义主题分类规则（模板见 [classification_rules_example.json](./references/classification_rules_example.json)）。
- `--zotero-dir "<路径>"`：自定义 Zotero 数据目录（默认 `~/Zotero`）。

路径不存在时脚本报 `not found` 并退出。出现 `Warning: Zotero has no collection` 时，从它列出的顶层分类里和用户确认正确的 `--root-collection` 再重跑。

脚本自动产出 5 个文件到 `--out-dir`：
- `00_zotero_audit_report.md`：文库体检报告（重复组、预印本→正式版可升级清单、收件箱待核对去重、`references.bib` 缺失清单、缺 PDF/DOI 清单）。
- `01_missing_from_zotero.bib`：手稿已引但 Zotero 缺失的条目，可在 Zotero 中 `文件 → 导入` 一键导入。
- `02_zotero_update.js`：基于 Zotero 官方 JS API 的安全整理脚本（默认 `DRY_RUN = true`，在 Zotero `工具 → 开发者 → Run JavaScript` 先预览，确认无误后改为 `false` 执行）：
  - 补全可从 `.bib` 或同标题副本匹配的缺失 DOI；
  - 将收件箱中**已在正式分类存在、无批注、无笔记且不握有唯一 PDF** 的重复副本移入回收站，执行前在 Zotero 内再检查一次；
  - 将 Zotero 其他目录中已命中的已引文献或正式发表版挂入对应正式分类；
  - 将新导入的 `.bib` 缺失文献按规则自动归入对应子集合。
- `missing_pdfs.csv`：缺 PDF 条目清单，可直接喂给 OA 检索脚本找开放获取全文。
- `audit_data.json`：完整结构化审计数据，可供下游脚本或 `pyzotero` 消费。

### 阶段 C：文献查新、雪球补漏与全文补齐

1. **按学科分库查新**：
   - 生物医学/临床：调用 `pubmed-database` + `literature-search-europepmc`
   - 工程/算法/跨学科/预印本：调用 `literature-search-openalex` + `literature-search-arxiv` + `literature-search-biorxiv`
2. **雪球查漏（前向施引 + 后向参考）**：
   - 使用 `scholarly.py snowball` 或 `filiation` 对核心种子文献做前后向引文追踪。
3. **补缺 PDF（开放获取查找 + 下载）**：
   - 对 `missing_pdfs.csv` 运行 OA 链接查找（如 `scholarly.py oa`）+ `paper-finder` 下载合法开放获取全文，拖入 Zotero 后右键“重新抓取元数据”。

### 阶段 D：写稿后期补引文与防幻觉核验

1. **按草稿缺口补引文**：针对稿件中待补引用的论断，使用学术检索技能或 `HuiyuLi-2000/citation-finder` 定位真实文献并输出 BibTeX，人工确认后导入 Zotero。
2. **参考文献与论断核查**：
   - 调用 `citation-checker` 核查参考文献元数据真实性、撤稿状态及论点支撑度；
   - 运行 `check_claims.py` 做数字、方向与语气强弱的逐句机械核对。
3. **终检闭环**：重新运行阶段 B，确保最终手稿 `references.bib` 与 Zotero 100% 同步。

---

## 执行给用户的汇报规范

每次运行 `zoya-lit-flow` 后，向用户简明汇报：
1. **文库状态摘要**（总条目、重复组、预印本可升级数、与 `.bib` 差集、缺 PDF/DOI 数）；
2. **生成的交付物路径**（使用可点击 `file://` 链接）；
3. **需要用户在 Zotero 客户端执行的 1–3 步安全操作**（如导入 `.bib`、以 `DRY_RUN` 预览并运行 `02_zotero_update.js`、或在插件管理器启用 Better BibTeX）。
