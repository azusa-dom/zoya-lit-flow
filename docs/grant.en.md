# Rehearse a grant response: can aim A1 answer a call criterion?

[中文版](grant.zh.md) · [Try the proposal first](proposal.en.md) · [Repository home](../README.md)

Here you will connect a research aim to a funding criterion and leave one honest blank. The call, link and criterion below are fictional. You do not need a funding opportunity to practise.

## 1. Get to aim A1

Run `python3 scripts/wizard.py` and enter **`4` (基金申请, grant application)** at the first prompt. Follow [steps 1–3 of the proposal exercise](proposal.en.md#1-give-the-wizard-one-claim) for the question, two reports and one aim. For the reader, use “funding reviewers”. After adding the aim, type `done`. The wizard then asks about the funding call. For your own project, start with the proposal if you have not settled on a real call.

## 2. Map one criterion

Answer the first three prompts in order. At `评审要求` (assessment criteria), type `new`, then answer the rest of the table.

| Prompt on screen | What to type |
|---|---|
| 基金/具体征集名称: call name | Training exercise only, no real call |
| 实际征集官方网页: call page | `https://example.org/tutorial-only` |
| 你核对公告的日期: date checked | `2026-01-10` |
| 哪一条评审要求: criterion | Mock criterion: explain how you will define success |
| 在公告哪一节或哪一页: location in the call | Mock call, section 1 |
| 对应哪个目标 ID: linked aim | `A1` |
| 打算怎样回应: planned response | Set a local error threshold in advance, then report exceedances by image condition. |
| 资源/预算依据是什么: resource and budget basis | `:skip` |
| 谁负责核实这一项: who checks this? | Researcher, for training only |

Type `done`. The preview should show **`C1 → A1 · 待补`** (incomplete). The aim supplies a way to define success, but the resources have not been confirmed. Leave them blank. `:skip` works only for prompts marked optional.

## 3. Check what is missing, then save a copy if you want one

Enter `full` and find C1. Check the criterion and its locator, linked aim, proposed response and who will verify it. Use `plan` if something needs changing. You can stay at the prompt while you think. `:back` takes you out of the save dialogue; `:cancel` exits without writing.

To save: `save` → `private/grant-first-run` → `yes`. Open **grant.md** and check that C1 is still marked incomplete. **project.json** keeps your answers and **evidence-map.json** keeps the evidence record. A completed row is labelled `待人工复核` (needs human review), not “compliant” or “eligible”. Output labels are in Chinese, but your answers stay in the language you typed.

**For a real call**: read the call's current official page before filling this in. Check eligibility, deadline, page limits and attachments there; record the actual section for each criterion. For UK applications, [UKRI's core questions](https://www.ukri.org/apply-for-funding/develop-your-application/responsive-mode-opportunities-funding-service-core-application-section-questions-and-assessment/core-section-questions-and-how-they-will-be-assessed/) can help you orient yourself. The call itself takes precedence. Confirm costs, computing resources, ethics and data access with the people responsible. The wizard does not verify the notice or submit anything.

[See the actual terminal transcript](terminal-grant.txt) · [Switch to your own Zotero bibliography](proposal.en.md#4-read-the-draft-then-decide-whether-to-save)
