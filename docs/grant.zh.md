# 做一遍基金对照：目标 A1 怎么答公告条款？

[Read this walkthrough in English](grant.en.md) · [练开题](proposal.zh.md) · [回到仓库](../README.md)

这次练的是**把一个研究目标对应到一条评审要求**，再看申请还缺什么。没有选定真实基金也能练：下面的名称、网址和条款完全是演示，不是真实征集。

## 1. 先做到目标 A1

运行 `python3 scripts/wizard.py`，第一问选 **`4`（基金申请）**。照[开题练习第 1–3 步](proposal.zh.md#1-先把问题说窄一点)录题目、两条证据和一个目标。读者可填「基金评审」。添加目标后输入 `done`，程序会继续问具体征集。**没有真实公告时，正式项目建议先选开题**，别拿演示内容充当条款。

## 2. 只对一条评审要求

逐行回答前三项。在「评审要求」下面输入 `new`，再逐行回答余下的：

| 它问什么 | 这次怎么答 |
|---|---|
| 基金/具体征集名称 | 教学模拟征集（不存在） |
| 实际征集官方网页 | `https://example.org/tutorial-only` |
| 你核对公告的日期 | `2026-01-10` |
| 哪一条评审要求 | 演示条款：说明如何界定成功 |
| 在公告哪一节或哪一页 | 模拟说明 §1 |
| 对应哪个目标 ID | `A1` |
| 打算怎样回应 | 预先定义局部误差门槛，按图像条件报告超差比例。 |
| 资源/预算依据是什么 | `:skip` |
| 谁负责核实这一项 | 研究者（教学） |

输入 `done`。预览应出现 **`C1 → A1 · 待补`**。这里故意没填资源：实验设计已经能回答「怎样算成功」，但还没写清要用哪些计算资源、谁能确认，就应该留待补。`:skip` 只用于提示有「可跳过」的项目，别拿假预算把它填满。

## 3. 在保存前看懂「待补」

输入 `full`，找到对照表里的 `C1`，核对条款位置、目标、拟回应和负责人。不对就输 `plan` 回去修。如果要先和导师确认，可以停在预览；`:cancel` 退出不保存，`:back` 可从保存提示回到预览。

要留一个副本时：`save` → `private/grant-first-run` → `yes`。打开 **grant.md** 看 `C1` 是否还标待补；**project.json** 保留记录，**evidence-map.json** 留作核查。资源填上后，状态最多会变成「待人工复核」，还不能当成合规或资格确认。

**换真实公告时**：先开官方当期页面，核对资格、截止日、页数和附件，再把真实条款位置写进表。比如英国项目可以先看 [UKRI 核心问题](https://www.ukri.org/apply-for-funding/develop-your-application/responsive-mode-opportunities-funding-service-core-application-section-questions-and-assessment/core-section-questions-and-how-they-will-be-assessed/)，但以当期征集为准。预算、算力、伦理和数据权限只写已经确认的；不清楚就留待补。程序不联网核验，也不提交申请。

[看实际终端对话](terminal-grant.txt) · [换成自己的 Zotero 项目书目](proposal.zh.md#4-看一眼成品满意再存)
