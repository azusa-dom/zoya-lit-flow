# zoya-lit-flow

[![tests](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml/badge.svg)](https://github.com/azusa-dom/zoya-lit-flow/actions/workflows/tests.yml)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文](README.md) · English

**Halfway through a long review, Zotero, your PDF folder and `references.bib` have usually stopped agreeing, and it is hard to recall which page supports which sentence. This repository first compares the three, then helps you turn what you have read into evidence tables, research gaps, and drafts for a proposal or grant.**

![Left: the three sources and their sizes. Middle: the differences found. Right: the preview log shown before any change](docs/overview.en.png)

This is the workflow I use for my own reading. It is written with the Python standard library only, so there is nothing to install, and everything runs on your own computer. Use it from a terminal, or install it as a skill and let Claude Code or Codex run it for you.

[Try it](#demo) · [Check your own library](#yours) · [From evidence to a proposal](#evidence) · [Use it with an AI assistant](#agent) · [Options](#options) · [FAQ](#faq)

| Your question | Script | What you get |
|---|---|---|
| Is every paper I cite in Zotero? | `zotero_audit_and_sync.py` | A report of the differences, a `.bib` of missing papers, an update script you can preview |
| Which studies support this sentence, and which contradict it? | `research.py --mode review` | An evidence table with page and figure references |
| What goes in the background, and what is still missing? | `--mode background`, `--mode gap` | Material grouped by claim, disagreements, and full texts still to check |
| How does a gap become a proposal or a grant? | `wizard.py`, one question at a time | Aims, comparators, decision rules and fallbacks; grant mode maps each aim to the call |

The reports, drafts and wizard prompts are written in Chinese. The English walkthroughs below show each prompt next to an English answer.

## Why it is safe to use

- **It never deletes an item.** Likely duplicates are listed with their annotations, notes and PDFs, and you merge them in Zotero. It never takes an item out of a collection or edits a DOI either.
- **You see every change first.** The update script runs inside Zotero and only lists its plan by default. Importing PDFs has its own switch, which is off.
- **Uncertain matches are left to you.** Anything matched only by title or file name is listed for checking and never acted on. Chinese papers without a DOI end up there too, so they are not reported as missing.
- **Renamed PDFs are recognised.** Local files are compared by content (MD5).
- **An abstract does not count as evidence.** Papers you have not read in full stay marked as pending, and a main paper and its supplement count as one study.
- **Every push is tested.** The demo library, the wizard and the update script are checked on macOS, Windows and Linux. The update script runs against a mock Zotero.

<a id="demo"></a>

## Try it

Both examples are made up and never touch your own Zotero. Get the code first:

```bash
git clone https://github.com/azusa-dom/zoya-lit-flow.git
cd zoya-lit-flow
```

On Windows, put each command below on one line without the trailing `\`, and use `py` instead of `python3`.

### Check a demo library

**Step 1. Build it**

```bash
python3 examples/make_demo.py
```

The new `demo/` folder holds a small Zotero library, a PDF folder and a `references.bib`. Its 11 papers include duplicates, an old preprint and missing DOIs, all planted on purpose.

**Step 2. Run the comparison**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --zotero-dir demo/zotero \
  --bib demo/references.bib \
  --pdf-root demo/pdfs \
  --inbox-collection 文献/00_待核对 \
  --rules demo/rules.json \
  --out-dir demo/out
```

**Step 3. Open `demo/out/00_zotero_audit_report.md`**

The report is in Chinese; `audit_data.json` holds the same results with English field names.

| Finding | Why |
|---|---|
| 2 papers missing from Zotero | `fern2024` exists only as a local PDF; `grove2025` is nowhere |
| 3 `.bib` entries to check | `amber2021` is in Zotero three times; `dahlia2019` and `shili2020` match by title only |
| 1 PDF to check | Its file name says `fern2024`, which Zotero does not have yet |
| 4 likely duplicates | `SURVEY02` is a spare copy; `NOTED001` has a note; `HASPDF01` holds the only PDF; `SAMENAME` shares a title but is another author's paper |
| 1 possible preprint upgrade | `JOURNAL1`, the published version of `PREPRINT`, sits in another collection |
| 1 suggested DOI | `NODOI001` has no DOI in Zotero, but the `.bib` file does |

The demo's `02_zotero_update.js` is for reading only, so please don't paste it into your real Zotero.

### Sort a demo set of evidence

```bash
python3 scripts/research.py --bib examples/demo.bib --project examples/project.json \
  --mode all --out-dir private/demo
```

Open `private/demo/gap.md`. The question is whether small targets can still be located after an image is shrunk. Translated, its table reads:

| Question | Reports coded | Studies | Support | Contradict | Indirect | Pending | Reading |
|---|---:|---:|---:|---:|---:|---:|---|
| Q1 | 3 | 2 | 1 | 1 | 0 | 0 | Direct evidence disagrees; compare the conditions |
| Q2 | 1 | 1 | 0 | 0 | 1 | 1 | Indirect evidence only; one report still to read |

Q1 has three reports, but two of them use the same images, so they count as one study.

To fill one in yourself, start with the proposal exercise. It takes one counterexample and turns it into an experiment you could run:

| What you practise | English | 中文 |
|---|---|---|
| Turn a counterexample into a study aim | [Proposal](docs/proposal.en.md) | [开题练习](docs/proposal.zh.md) |
| Map an aim to a funding criterion | [Grant](docs/grant.en.md) | [基金练习](docs/grant.zh.md) |

<a id="yours"></a>

## Check your own library

**Step 1. Find three paths**

| What | Where |
|---|---|
| Zotero data directory | Zotero Settings → Advanced → Files and Folders → Data Directory Location. If it is `~/Zotero`, you can leave it out |
| Your `references.bib` | Your LaTeX project, or the file Better BibTeX keeps exported |
| Your PDF folder (optional) | PDFs at the top level, plus subfolders that start with two digits, such as `01_surveys` |

**Step 2. Tell it what your collections are called**

The default main collection is `文献` ("literature"), so set `--root-collection` to the name of yours. If the name does not match, the script lists the top-level collections it found.

If you drop new papers into a "to sort" collection first, give its full path with `--inbox-collection`, for example `Thesis/To sort`. Likely duplicates are listed one by one for that collection only.

**Step 3. Quit Zotero and run it**

```bash
python3 scripts/zotero_audit_and_sync.py \
  --bib ~/papers/review/references.bib \
  --pdf-root ~/papers/pdfs \
  --root-collection Thesis \
  --inbox-collection "Thesis/To sort" \
  --out-dir private/audit-1
```

To check only which cited papers are missing, `--bib`, `--root-collection` and `--out-dir` are enough. Use a new `--out-dir` each time; earlier results are never overwritten.

**Step 4. Read before you run anything**

| File | What it is for |
|---|---|
| `00_zotero_audit_report.md` | The full report. Start here |
| `01_missing_from_zotero.bib` | Papers you cite that Zotero lacks |
| `02_zotero_update.js` | The update script to run inside Zotero |
| `missing_pdfs.csv` | Items without a PDF, for a full-text search |
| `audit_data.json` | The same results for other programs |

Work through the duplicates, preprints and suggested DOIs in Zotero by hand, using the report as your list.

**Step 5. Apply it in Zotero**

The update script does three things: it adds items to collections (creating them if needed), tags candidates, and imports PDFs if you ask it to. So far it has only been tested against a mock Zotero, so make a copy of the data directory before your first real run.

1. Choose `File → Import`, pick `01_missing_from_zotero.bib`, and untick "Place imported collections and items into new collection".
2. Choose `Tools → Developer → Run JavaScript`, paste in all of `02_zotero_update.js` and click **Run**. This pass only prints a log, with `[DRY]` in front of every planned change.
3. To import local PDFs as well, set `ALLOW_PDF_IMPORTS` to `true` and preview again.
4. Read the log line by line. When you agree with it, change `const DRY_RUN = true;` to `false` and click **Run** again.
5. Run the comparison again with a new `--out-dir`. Don't reuse an old update script.

<a id="evidence"></a>

## From evidence to a proposal

The easiest way is to follow the wizard, which asks one question at a time:

```bash
python3 scripts/wizard.py
```

1. Choose a purpose (background, gap, proposal or grant) and write down the claim you want to test.
2. Record the evidence paper by paper: how much you read, whether it supports or contradicts the claim, on which page, and with what limits.
3. Plan the next step. A proposal asks for a comparator, an outcome and a decision rule. A grant also asks for the call's criteria and your resources, and you can leave open items blank.
4. Read the preview. Files are written only after you type `save`, name a new folder and type `yes`.

`:back` goes back one step and `:cancel` leaves without saving. A [detailed guide](docs/interactive-tutorial.md) is available in Chinese ([PDF](docs/interactive-tutorial.pdf)).

### With a longer reading list

**Step 1.** Right-click your project collection in Zotero, export it with Better BibTeX, and create an evidence table to fill in:

```bash
python3 scripts/research.py --bib private/references.bib --init private/project.json \
  --title 'Project title' --claim 'The claim to test' --scope 'Databases, dates and inclusion criteria'
```

**Step 2.** Check each paper against its full text. Change `pending` to `supports`, `challenges` or `indirect`, and fill in the page, the finding and its limits. The [recording rules](references/research_workflow.md) (in Chinese) explain each field.

**Step 3.** Write the draft. `--mode` can be `review`, `background`, `gap`, `proposal`, `grant` or `all`:

```bash
python3 scripts/research.py --bib private/references.bib --project private/project.json \
  --mode gap --out-dir private/gap-1
```

The script checks that your records are complete. It does not read PDFs or guess at findings. `private/` is in `.gitignore`, so it will not be committed.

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

Start a new session. To check your library:

```text
Use zoya-lit-flow to check my Zotero library.
The bib file is at [path to references.bib] and my PDFs are in [path to PDF folder].
My main collection is [name] and unsorted papers are in [collection path].
Tell me the three findings that matter most. I will run the update script in Zotero myself.
```

To work through evidence:

```text
Use zoya-lit-flow to check this claim: [your claim].
List what supports it, what contradicts it, and the pages. Mark anything not read in full as pending.
Then turn the gap into an experiment I could run, and show me a preview first.
```

### Optional editing after the first draft

The assistant shows you the full draft, then asks once whether to keep it or prepare a second version (大道至简). The default is to keep the draft. If you opt in, [`writing-clearly-and-concisely`](https://github.com/obra/the-elements-of-style/tree/main/skills/writing-clearly-and-concisely) cuts filler and replaces inflated wording. [`academic-humanizer`](https://github.com/AIScientists-Dev/academic-humanizer) then checks each claim against the available evidence, including citations, numbers and limits. You get a separate revision and a note on anything still unverified.

For an existing draft, ask “Use zoya-lit-flow’s 大道至简 pass on this text and keep the original for comparison.” The [assistant](SKILL.md) handles this step in conversation. The terminal scripts do not run editing skills. See the [worked example](references/research_workflow.md#editing) in Chinese.

<a id="options"></a>

## Options

### `zotero_audit_and_sync.py`

| Option | Default | What it does |
|---|---|---|
| `--out-dir` | required | Where to write the results; must be a new folder |
| `--bib` | not compared | Your draft's `.bib` file |
| `--pdf-root` | not compared | Your local PDF folder |
| `--zotero-dir` | `~/Zotero` | Zotero data directory |
| `--root-collection` | `文献` | The main collection for your review |
| `--inbox-collection` | not checked | Full path of your "to sort" collection |
| `--watchlist-collection` | not checked | A collection of candidates; those not yet filed get a tag |
| `--rules` | no automatic filing | Filing rules, described below |

### Filing rules

Copy [classification_rules_example.json](references/classification_rules_example.json), edit it and pass it with `--rules`. Items you name are filed first, then the keyword rules are tried from top to bottom. Anything left goes to `default_collection`.

| Field | What to write |
|---|---|
| `by_bib_key` | Citation key → collection path |
| `by_zotero_key` | Zotero item key → collection path |
| `by_pdf_filename` | File name → `collection` (where to file it), plus either `zotero_key` (which item it is) or `attach_to_key` (attach it to that item) |
| `keyword_rules` | Regular expressions matched against title, venue and item type |

### `research.py`

| Option | What it does |
|---|---|
| `--bib` | Your project's `.bib` file, required |
| `--init` | Create an evidence table to fill in; needs `--title`, `--claim` and `--scope` |
| `--project` | An evidence table you have filled in |
| `--mode` | Which draft to write; `review` by default |
| `--out-dir` | Where to write the drafts; must be a new folder |

<a id="faq"></a>

## FAQ

**It says `not found` and stops.**
One of the paths is wrong. The script stops there, because carrying on would give you a report that falsely says nothing is missing.

**It waits a minute, then says `snapshot timed out`.**
Zotero is using the database. Quit Zotero and run it again.

**It says `Choose a new --out-dir`.**
That folder already exists. Use another name, such as `private/audit-2`.

**It says `Ambiguous collection paths`.**
Two collections at the same level share a name, or a name contains `/`. Rename one and try again.

**Almost everything is reported as outside the main collection.**
`--root-collection` does not match your collection's name. The warning in the terminal lists the top-level collections you have.

**Some PDFs were not picked up.**
Only the top level and first-level subfolders that start with two digits are scanned. Rename `surveys` to `01_surveys` and it will be included.

**Are group libraries included?**
Only your personal library is checked.

**Does it upload anything?**
The scripts never go online. Whatever the update script writes into Zotero is uploaded by your own Zotero sync, if you use it.

**I used an earlier version. What changed?**
It used to trash duplicates, fill in DOIs and move items between collections. Those now appear in the report only. Please don't run an update script made by the old version.

**Can I use it alongside Zotero MCP?**
Yes, though this repository does not need it. Version 0.18.1 of `zotero-mcp-server` on PyPI was hijacked to carry malware on 10 December 2026, and the 0.18.2 GitHub release and Docker image were affected too ([incident analysis](https://www.stepsecurity.io/blog/zotero-mcp-server-pypi-compromised)). Check the [upstream changelog](https://github.com/54yyyu/zotero-mcp/blob/main/CHANGELOG.md) before installing, and avoid both versions.

## Tools that go well with it

| Task | What I use |
|---|---|
| Library and citation keys | [Zotero](https://www.zotero.org/) + [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) |
| Passage search in my own PDFs | [ZotPilot](https://github.com/xunhe730/ZotPilot) |
| Following citations both ways | [Filiation](https://github.com/codevector-2003/filiation) |
| Finding a source for a claim | [citation-finder](https://github.com/HuiyuLi-2000/citation-finder) |
| Checking the library, sorting the evidence | This repository |

All of them are optional. The evidence table draws on the Cochrane Handbook and evidence gap maps, among others; the sources are listed under [design notes](references/research_workflow.md#设计依据与可参考的项目) (in Chinese).

## Contributing

If something was flagged wrongly or missed, open an [issue](https://github.com/azusa-dom/zoya-lit-flow/issues) with the line from the report. You don't need to share your library. After changing the code, run:

```bash
python3 -m unittest discover -s tests
```

Before you commit, go through the [release checklist](references/release.md) (in Chinese) to make sure no real references or paths are included.

[MIT](LICENSE) © 2026 Zoya
