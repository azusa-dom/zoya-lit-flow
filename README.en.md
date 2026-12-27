# zoya-lit-flow

[![tests](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml/badge.svg)](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文](README.md) · English

**Halfway through a long review, Zotero, your PDF folder and `references.bib` have usually stopped agreeing. This script compares all three, tells you where they differ, and writes a Zotero update script that you preview before anything changes.**

![Left: the three sources and their sizes. Middle: the differences found. Right: the preview log shown before any change](docs/overview.en.png)

This is the workflow I use for my own library. It is one Python file that needs only the standard library. Run it from a terminal, or install it as a skill and let Claude Code or Codex run it for you.

[Try the demo library](#demo) · [Use your own library](#yours) · [Use it with an AI assistant](#agent) · [Options](#options) · [FAQ](#faq)

## Why it is safe to point at your library

- **It reads a copy.** The script copies `zotero.sqlite` to a temporary folder first, so Zotero can stay open.
- **Changes go through Zotero's own API.** The update script runs inside Zotero and only lists its plan by default. It acts once you have read the log and changed `DRY_RUN` to `false`.
- **Duplicates worth keeping are kept.** A copy with annotations, with a note, or with the only PDF is listed for you to merge by hand. So is a paper with the same title but a different first author. Notes, annotations and PDFs are checked again inside Zotero right before anything moves to the trash.
- **Renamed PDFs are recognised.** Local files are compared by content (MD5), so a renamed or re-downloaded PDF is still the same paper.
- **Chinese papers without a DOI are matched.** Chinese titles take part in matching, so CNKI imports are not reported as missing.
- **The update script is tested.** Every push builds one from the demo library and runs it against a mock Zotero, checking what was trashed and what was kept.

<a id="demo"></a>

## Try the demo library

This takes about two minutes and never touches your own Zotero.

**Step 1. Get the code**

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git
cd zoya-lit-flow
```

**Step 2. Build a demo library**

```bash
python3 examples/make_demo.py
```

The new `demo/` folder holds a small Zotero library, a PDF folder and a `references.bib`. Its 11 papers are made up, with duplicates, an old preprint and missing DOIs planted on purpose.

**Step 3. Run the comparison**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --zotero-dir demo/zotero \
  --bib demo/references.bib \
  --pdf-root demo/pdfs \
  --inbox-collection 文献/00_待核对 \
  --rules demo/rules.json \
  --out-dir demo/out
```

On Windows, put the command on one line without the trailing `\`, and use `py` instead of `python3`.

**Step 4. Open the report**

Open `demo/out/00_zotero_audit_report.md` in any editor. The report is written in Chinese; `audit_data.json` holds the same results with English field names. This is what it finds:

| Finding | Why |
|---|---|
| 2 papers missing from Zotero | The PDF for `fern2024` is on disk; `grove2025` is nowhere |
| 1 duplicate safe to trash | `SURVEY02` has no annotations, note or PDF, and the same paper is already filed |
| 3 duplicates kept | `NOTED001` has a note, `HASPDF01` holds the only PDF, `SAMENAME` shares a title but not an author |
| 1 preprint to upgrade | `JOURNAL1`, the published version of `PREPRINT`, sits in another collection |
| 1 DOI to fill in | `NODOI001` has no DOI in Zotero, but the `.bib` file does |

Once this table makes sense, move on to your own library. The demo's `02_zotero_update.js` is for reading only, so please don't paste it into your real Zotero.

<a id="yours"></a>

## Use your own library

**Step 1. Find three paths**

| What | Where |
|---|---|
| Zotero data directory | Zotero Settings → Advanced → Files and Folders → Data Directory Location. If it is `~/Zotero`, you can leave it out |
| Your `references.bib` | Your LaTeX project, or the file Better BibTeX keeps exported |
| Your PDF folder (optional) | PDFs at the top level, plus subfolders that start with two digits, such as `01_surveys` |

To have a PDF attached to its entry automatically, name it `citekey_anything.pdf`, for example `smith2024_strain_review.pdf`.

**Step 2. Tell it what your collections are called**

The default main collection is `文献` ("literature"), so set `--root-collection` to the name of yours. If the name does not match, the script lists the top-level collections it found.

If you drop new papers into a "to sort" collection first, give its full path with `--inbox-collection`, for example `Thesis/To sort`. Duplicate clean-up and automatic filing only happen inside that collection.

**Step 3. Run it**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --bib ~/papers/review/references.bib \
  --pdf-root ~/papers/pdfs \
  --root-collection Thesis \
  --inbox-collection "Thesis/To sort" \
  --out-dir zotero_sync
```

To check only which cited papers are missing, `--bib`, `--root-collection` and `--out-dir` are enough.

**Step 4. Read before you run anything**

| File | What it is for |
|---|---|
| `00_zotero_audit_report.md` | The full report. Start here |
| `01_missing_from_zotero.bib` | Papers you cite that Zotero lacks, ready to import |
| `02_zotero_update.js` | The update script to run inside Zotero |
| `missing_pdfs.csv` | Items without a PDF, for a full-text search |
| `audit_data.json` | The same results for other programs |

**Step 5. Apply it in Zotero**

Before your first real run, quit Zotero and make a copy of the data directory.

1. Choose `File → Import`, pick `01_missing_from_zotero.bib`, and untick "Place imported collections and items into new collection".
2. Choose `Tools → Developer → Run JavaScript`, paste in all of `02_zotero_update.js` and click **Run**. This pass only prints a log, with `[DRY]` in front of every line.
3. Read the log line by line. When you agree with it, change `const DRY_RUN = true;` to `false` and click **Run** again.
4. Repeat the command from Step 3 to confirm that the differences are gone.

Trashed duplicates stay in Zotero's trash, where you can restore them.

<a id="agent"></a>

## Use it with an AI assistant

Clone the repository into your assistant's skill folder:

```bash
# Claude Code
git clone https://github.com/azusa-dom/zoya-lit-flow.git ~/.claude/skills/zoya-lit-flow
```

```bash
# Codex and other assistants that read ~/.agents/skills
git clone https://github.com/azusa-dom/zoya-lit-flow.git ~/.agents/skills/zoya-lit-flow
```

Start a new session and fill in your own paths:

```text
Use zoya-lit-flow to check my Zotero library.
The bib file is at [path to references.bib] and my PDFs are in [path to PDF folder].
My main collection is [name] and unsorted papers are in [collection path].
Tell me the three findings that matter most. I will run the update script in Zotero myself.
```

[SKILL.md](SKILL.md) (in Chinese) also covers what comes next: searching by discipline, following citations, finding full text, and checking claims against their sources.

<a id="options"></a>

## Options

| Option | Default | What it does |
|---|---|---|
| `--out-dir` | required | Where to write the results |
| `--bib` | not compared | Your draft's `.bib` file |
| `--pdf-root` | not compared | Your local PDF folder |
| `--zotero-dir` | `~/Zotero` | Zotero data directory |
| `--root-collection` | `文献` | The main collection for your review |
| `--inbox-collection` | not checked | Full path of your "to sort" collection |
| `--watchlist-collection` | not checked | A collection of candidates; those not yet filed get a tag |
| `--rules` | no automatic filing | Filing rules, described below |

### Automatic filing

Copy [classification_rules_example.json](references/classification_rules_example.json), edit it and pass it with `--rules`. Items you name are filed first, then the keyword rules are tried from top to bottom. Anything left goes to `default_collection`.

| Field | What to write |
|---|---|
| `by_bib_key` | Citation key → collection path |
| `by_zotero_key` | Zotero item key → collection path |
| `by_pdf_filename` | File name → `collection` (where to file it), `zotero_key` (which item it is) or `attach_to_key` (attach it as a supplement) |
| `keyword_rules` | Regular expressions matched against title, venue and item type |

<a id="faq"></a>

## FAQ

**It says `not found` and stops.**
One of the paths is wrong. The script stops there, because carrying on would give you a report that falsely says nothing is missing.

**Almost everything is reported as outside the main collection.**
`--root-collection` does not match your collection's name. The warning in the terminal lists the top-level collections you have.

**Some PDFs were not picked up.**
Only the top level and first-level subfolders that start with two digits are scanned. Rename `surveys` to `01_surveys` and it will be included.

**Does it upload anything?**
The comparison never goes online. When the update script imports a PDF that has no matching entry, it asks Zotero to recognise the metadata, and Zotero goes online for that.

**Can I use it alongside Zotero MCP?**
Yes. Version 0.18.1 of `zotero-mcp-server` on PyPI was hijacked to carry malware on 10 December 2026, and the 0.18.2 GitHub release and Docker image were affected too ([incident analysis](https://www.stepsecurity.io/blog/zotero-mcp-server-pypi-compromised)). Check that you are installing 0.18.0.

## Tools that go well with it

| Task | What I use |
|---|---|
| Library and citation keys | [Zotero](https://www.zotero.org/) + [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) |
| Passage search in my own PDFs | [ZotPilot](https://github.com/xunhe730/ZotPilot) |
| Following citations both ways | [Filiation](https://github.com/codevector-2003/filiation) |
| Finding a source for a claim | [citation-finder](https://github.com/HuiyuLi-2000/citation-finder) |
| Comparing and syncing all three | This repository |

All of them are optional.

## Contributing

If something was flagged wrongly or missed, open an [issue](https://github.com/azusa-dom/zoya-lit-flow/issues) with the line from the report. You don't need to share your library. After changing the code, run:

```bash
python3 -m unittest discover -s tests
```

[MIT](LICENSE) © 2026 Zoya
