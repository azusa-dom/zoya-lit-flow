# zoya-lit-flow

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero-brightgreen.svg)](#)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Antigravity%20%7C%20Claude%20Code%20%7C%20Codex-8A2BE2.svg)](SKILL.md)

**Zoya's Literature Workflow (`zoya-lit-flow`)** — 一套以 **Zotero + Better BibTeX** 为唯一真值源的端到端文献库管理、查找补充、去重核验与安全同步工作流。既可作为 **AI Agent Skill** 一句话调用，也可作为 **零依赖 Python CLI** 独立运行。

An end-to-end, conflict-free academic literature management workflow built around **Zotero + Better BibTeX** as the single source of truth. Designed to work both as a drop-in **AI Agent Skill** and as a **zero-dependency standalone Python CLI**.

---

## Why `zoya-lit-flow`?

Writing a long literature review or thesis often causes drift across three places:
1. **Your Zotero library** (duplicate imports, stale preprints, missing DOIs, unfiled inbox items)
2. **Your local/iCloud PDF folder** (newly downloaded & renamed PDFs not yet synced into Zotero)
3. **Your manuscript `references.bib`** (cited papers missing from Zotero or sitting outside your review collection)

Directly writing to `zotero.sqlite` with scripts risks locking the database or corrupting Zotero Cloud Sync. **`zoya-lit-flow` solves this cleanly**: it audits a read-only temporary snapshot of `zotero.sqlite` against both your local PDF tree and your `references.bib`, then generates a **`DRY_RUN`-first official Zotero JavaScript updater** that executes safely inside Zotero's own transactional API.

---

## 4-Layer Architecture

```mermaid
flowchart LR
    A["1. Source of Truth\nZotero + Better BibTeX"] <--> B["2. AI Library Bridge\nZotPilot / Zotero MCP Plugin"]
    C["3. Discovery & Snowballing\nPubMed · Europe PMC · OpenAlex\narXiv · bioRxiv · Filiation"] --> A
    D["Local PDF Folder\n(--pdf-root)"] --> E["4. Audit & Safe Sync\nzotero_audit_and_sync.py"]
    F["Manuscript references.bib\n(--bib)"] --> E
    A -. "Read-only snapshot" .-> E
    E --> G["01_missing_from_zotero.bib\n02_zotero_update.js (DRY_RUN)"]
    G -- "Official Zotero JS API" --> A
```

| Layer | Tools | Role |
|---|---|---|
| **1. Source of Truth** | [Zotero](https://www.zotero.org/) + [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) | Single source of truth for PDFs, metadata, stable citekeys, and synced `.bib` |
| **2. AI Library Bridge** | [ZotPilot](https://github.com/xunhe730/ZotPilot) (passage-level semantic search) or Zotero MCP Plugin | Fine-grained local PDF retrieval, DOI/BibTeX ingestion, and tagging |
| **3. Discovery & Snowballing** | PubMed / Europe PMC / OpenAlex / arXiv / bioRxiv skills + `scholarly.py` + optional [Filiation](https://github.com/codevector-2003/filiation) | Cross-domain search, forward/backward citation chasing, and OA PDF lookup |
| **4. Sync & Verification** | `citation-checker` + `check_claims.py` + optional [citation-finder](https://github.com/HuiyuLi-2000/citation-finder) + **`zotero_audit_and_sync.py`** | Claim-level fact checking, three-way diffing, and safe Zotero sync |

---

## Core Features

- **100% Lock-Free & Read-Only Snapshot**: Copies `zotero.sqlite` (+ WAL/SHM) into a temp directory before inspection—safe even while Zotero Desktop and Zotero Sync are running.
- **Three-Way Diff (`Zotero` ↔ `--pdf-root` ↔ `--bib`)**:
  - Compares local PDFs by **MD5 hash**, filename, and BibTeX key prefix so renamed or re-downloaded PDFs never trigger duplicates.
  - Exports manuscript references missing from Zotero into `01_missing_from_zotero.bib`.
  - Auto-attaches local PDFs (including supplementary files) and auto-imports standalone PDFs via `Zotero.Attachments.importFromFile`.
- **Preprint → Published Upgrade Detection**: Flags items stored as arXiv/preprint DOIs inside your review collection when a published journal/conference version already exists in Zotero.
- **Annotation & Note Protection Guard**: Checks both PDF annotation count and attached note count before marking any inbox duplicate for removal—**never touches annotated items**.
- **Safe `DRY_RUN` Official Zotero JS Updater**: Runs via `Tools → Developer → Run JavaScript` using official `Zotero.Items` / `Zotero.Collections` transactions, fully preserving Zotero Cloud Sync integrity.

---

## Installation

### Option 1: Install as an AI Agent Skill

Works with Antigravity, Claude Code, Codex, Gemini CLI, and any agent supporting `~/.agents/skills/`:

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git ~/.agents/skills/zoya-lit-flow
```

Then ask your agent:
> *"Run `zoya-lit-flow` to audit my Zotero library against `references.bib` and my local PDF folder."*

### Option 2: Use Standalone via CLI

Requires **Python 3.9+** only (zero third-party packages):

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git
python3 zoya-lit-flow/scripts/zotero_audit_and_sync.py --help
```

---

## Usage

### 1. Run Audit & Generate Sync Bundle

```bash
python3 ~/.agents/skills/zoya-lit-flow/scripts/zotero_audit_and_sync.py \
  --bib "/path/to/manuscript/references.bib" \
  --pdf-root "/path/to/local/PDF_folder" \
  --root-collection "文献" \
  --inbox-collection "文献/00_待核对" \
  --rules "/path/to/classification_rules.json" \
  --out-dir "./zotero_sync"
```

#### CLI Arguments

| Flag | Default | Description |
|---|---|---|
| `--zotero-dir` | `~/Zotero` | Path to your Zotero data directory |
| `--bib` | *(optional)* | Path to project `references.bib` |
| `--pdf-root` | *(optional)* | Authoritative local PDF directory (supports `00_`–`99_` numbered subfolders + root PDFs) |
| `--root-collection` | `文献` | Target root collection in Zotero |
| `--inbox-collection` | *(optional)* | Triage/inbox collection path (e.g. `文献/00_待核对`) for safe zero-annotation dedup |
| `--watchlist-collection` | *(optional)* | Watchlist collection path to scan & tag unfiled candidate papers |
| `--rules` | *(optional)* | Custom JSON classification rules (see [example](references/classification_rules_example.json)) |
| `--out-dir` | *(required)* | Output directory for the generated sync bundle |

#### Generated Deliverables (`--out-dir`)

| File | Purpose |
|---|---|
| `00_zotero_audit_report.md` | Full health report: duplicates, preprint upgrades, missing refs, PDF diffs, missing DOIs/PDFs |
| `01_missing_from_zotero.bib` | Manuscript citations missing from Zotero, ready for `File → Import` |
| `02_zotero_update.js` | Official Zotero JS Runner script (`DRY_RUN = true` by default) |
| `missing_pdfs.csv` | Items missing PDF attachments (ready for OA lookup tools) |
| `audit_data.json` | Machine-readable JSON for custom pipelines or `pyzotero` |

### 2. Apply Updates Safely Inside Zotero (3 Steps)

1. **Enable Better BibTeX** *(one-time)*: Open Zotero `Tools → Add-ons` and make sure **Better BibTeX** is enabled.
2. **Import Missing Entries**: Click `File → Import` → select `01_missing_from_zotero.bib` *(uncheck "Place imported collections and items into new collection")*.
3. **Run the Official JS Updater**: Open `Tools → Developer → Run JavaScript`, paste `02_zotero_update.js`:
   - Keep `const DRY_RUN = true;` and click **Run** to inspect the complete planned action log.
   - Change to `const DRY_RUN = false;` and click **Run** to apply safely and sync via Zotero Cloud.

---

## Customizing Classification Rules

Create a `classification_rules.json` (template in [`references/classification_rules_example.json`](references/classification_rules_example.json)) supporting:
- `by_bib_key`: exact BibTeX citekey → Zotero collection path
- `by_zotero_key`: exact Zotero item key → Zotero collection path
- `by_pdf_filename`: map local PDFs to a target collection, existing Zotero key, or `attach_to_key` (for supplementary files)
- `keyword_rules`: ordered regex rules over title/venue/type

---

## Security & Safety Notes

- **Never write directly to `zotero.sqlite`** while Zotero Desktop or Zotero Sync is active.
- **Supply-Chain Advisory (`zotero-mcp-server`)**: If you use PyPI `zotero-mcp-server` (`54yyyu/zotero-mcp`), avoid compromised versions **`0.18.1` and `0.18.2`**; pin to audited `0.18.0` or use Zotero's native MCP plugin / `ZotPilot` instead.

---

## Repository Layout

```text
zoya-lit-flow/
├── SKILL.md                                    # AI Agent Skill instructions
├── README.md                                   # Documentation
├── LICENSE                                     # MIT License
├── .gitignore
├── scripts/
│   └── zotero_audit_and_sync.py                # Zero-dependency Zotero auditor & sync generator
└── references/
    └── classification_rules_example.json       # Custom classification rules template
```

## License

MIT License © 2026 Zoya
