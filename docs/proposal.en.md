# Rehearse a proposal: does low global error tell you enough about local error?

[中文版](proposal.zh.md) · [Try the grant exercise](grant.en.md) · [Repository home](../README.md)

Start with one counterexample and turn it into an experiment worth discussing. All reports, page numbers and measurements in this exercise are fictional. You do not need to open Zotero or use your own papers.

## 1. Give the wizard one claim

Open a terminal in the extracted **zoya-lit-flow** folder that contains `scripts`. On a Mac, type `cd` followed by a space, drag that folder into the terminal, and press Return. Run this with Python 3.9 or later:

~~~bash
python3 scripts/wizard.py
~~~

The prompts are in Chinese. The table gives the prompt to look for and an English answer you can type. Enter one answer at a time and press Return. Do not type the backticks.

| Prompt on screen | What to type |
|---|---|
| 研究背景 / 证据缺口 / 开题 / 基金申请: choose a task | `3` for a proposal |
| 项目标题: project title | Can global error tell us whether local strain is accurate? |
| 这次要核对…: claim to check | At the same cardiac phase, global strain error below 1 percentage point implies error below 3 percentage points in a predefined abnormal region. |
| 读者是谁: intended reader | My proposal supervisor |
| 这批证据覆盖…: scope | Synthetic cine CMR exercise only; no literature search |
| 项目级 UTF-8 .bib 文件路径: project bibliography | `examples/cine-cmr-demo.bib` |

These thresholds are just for the exercise. Picking a reader and a narrow claim makes it easier to tell which evidence should change your decision.

## 2. Record a counterexample and an unchecked abstract

At `输入 citekey 录入` (enter a citation key), type `DEMO_CMR_B`. The key identifies this report in the bibliography.

| Prompt on screen | What to type |
|---|---|
| 你核对了什么？ What did you check? | `full_text` |
| 这篇是什么证据？ What does it show about the claim? | `challenges` |
| 研究 ID: study ID | `S02` |
| 原文位置: where in the report? | Fictional report, p. 6, Fig. 3 |
| 实际观察到了什么: observation | In a low-contrast simulation, global error was 0.8 percentage points and predefined-region error was 5.0. |
| 什么条件不适用: limitation | Low-contrast simulation only; cannot estimate the rate in patients. |

At the citation prompt again, enter `DEMO_CMR_D` and then `abstract`. The wizard lists it as `待核` (pending check) and does not ask you to give it a direction. Type `list` to check both entries, `edit 1` if the first needs fixing, and then `done`. Expect one coded report, one study ID and one report pending.

Pause here. The global error of 0.8 passed the threshold; the local error of 5.0 did not. That breaks the blanket claim. What you can test next is **when** this happens. An unread abstract counts towards neither side. In a real review, use the same study ID for two reports from the same cohort or set of simulations.

## 3. Plan an experiment that could change your mind

For `还欠缺哪种直接证据` (what is missing?), write: **Vary region size and image contrast separately in the same simulated series. Pair global and local errors case by case.**

Enter `new` to add an aim. Answer each prompt in order:

| Prompt on screen | A short answer for this run |
|---|---|
| 拟检验什么: aim | Find conditions where global error passes but local error does not. |
| 准备用什么方法: method | Cross region size with image contrast in simulations with known deformation, at the same phase. |
| 对照或参照标准: comparator or reference | Prescribed regions and deformation, plus a no-defect control. |
| 主要结局: main outcome | Among cases below 1 percentage point globally, the proportion at or above 3 in the predefined region. |
| 什么结果会让你改主意: decision rule | One clear counterexample rejects the blanket claim; report errors and uncertainty by condition. |
| 里程碑: milestone | Freeze design in month one; finish error table in month two. |
| 最可能在哪一步失败: risk | Some low-contrast cases may fail tracking. |
| 备选方案: fallback | Report failures separately; do not count them as zero error. |

Type `done` once the aim is listed as `A1`. Before saving, ask yourself who defined the abnormal region and whether the estimate and reference measure the same phase. If either is unclear, type `plan` to revise.

## 4. Read the draft, then decide whether to save

Type `full` for the full preview. Use `evidence` to revise a source, `plan` to revise the experiment, or `setup` to revisit the question and scope. If the change makes your previous checks inapplicable, the wizard asks before resetting. Answer `no` to keep the original.

Need time to think? Leave the terminal open at the prompt. Type `:back` in the save dialogue to return to the preview, or `:cancel` to exit without writing files. A closed session does not resume.

To save: `save` → `private/proposal-first-run` → `yes`. Choose a new directory name on repeat runs; existing directories are not overwritten. Open **proposal.md** to see whether the counterexample leads to aim A1. **evidence-map.json** contains the evidence table and **project.json** can be reused by the batch command. The Markdown headings and labels remain in Chinese; your answers are kept as typed.

**Use your own papers next.** In Zotero, right-click one project collection, choose **Export Collection…**, select **Better BibTeX**, and keep the `.bib` in a private folder. Do not export notes or attachments. Enter that path instead of the sample path. Start with a few papers that could change your decision. If you have not checked the full text, use `abstract` or `metadata`.

The [actual terminal transcript](terminal-proposal.txt) includes three extra reports, so its counts differ. Once you have a particular funding call in mind, try the [grant exercise](grant.en.md).
