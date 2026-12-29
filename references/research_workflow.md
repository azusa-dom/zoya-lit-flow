# 从论断追到原文，再到要做的研究

目标不是自动写完申请。你需要能回答：**哪项研究、在哪个条件下、用什么参照、支持哪一句？** 把已有证据和拟验证的计划放在不同字段里。

## 1 · 建表和核对

先运行 [示例](../README.md#demo)，对照 [合成项目](../examples/project.json) 看结果。真实项目请用 `--init`，不要直接替换演示数据；真实记录需要程序生成的来源指纹。

项目保存 `version: 1`、标题 `title`、来源与纳入范围 `scope`、截止日期 `as_of`（YYYY-MM-DD）。示例有 `demo: true`，不要把教学数据用于正文。建议同时保存检索记录：数据库、检索式、检索日、时间窗、纳排条件、补检路径、全文可获得性。

| 对象 | 必填内容 | 关键判断 |
|---|---|---|
| `questions[]` | `id`、`claim`；用于开题的另填 `gap` | 一行一个可检验论断；缺口由研究者提出，不从空格自动推断 |
| `evidence[]` | `question` 对应问题 ID；`citekey` 对应书目；保留 `source_id` | 一条记录是一份报告对一个具体问题的一条观察，不是简单的“论文好坏” |
| 证据类型 | `kind` = `supports` / `challenges` / `indirect` / `pending` | 支持、直接反例、仅间接相关、仍待核对。直接反例要求研究实测了可比结局，不能把未报告当成反对 |
| 接触材料 | `access` = `full_text` / `abstract` / `metadata` | 本工具采用保守规则：非全文一律待核；摘要可帮助筛选，不进入方向统计 |
| 已核观察 | `study`、`locator`、`finding`、`limit` | 研究 ID、可复核的页码/表图/章节、准确发现和适用边界；提取数值时写清时间点、分母、方向、置信区间及单位 |

同一研究的主文和补充报告共享研究 ID，不同报告保留不同引用键。同一篇报告描述两个独立研究时，可用同一引用键和两个研究 ID。相同研究可能既有支持也有反例，例如测量条件不同；列和不可作为分母。若研究重叠关系没查清，先保留待核，并做合并/不合并两种敏感性检查。

**更新文献时**：保留旧版项目。重新导出 `.bib` 后，在新目录再跑一次。未编码书目会出现在 `evidence-map.json → uncoded_citekeys`。可另用 `--init private/new-source-index.json` 生成新表，只复制已确认的新记录行。若旧 citekey 消失，或 DOI、题名、年份改变引发来源指纹报错，先核对是否换版或改名，再重新绑定。程序不会自动迁移原来的结论。

**输入限制**：普通 UTF-8 BibTeX/BibLaTeX，每条记录的开头另起一行；支持括号、花括号、引号及嵌套标题。不要依赖宏展开、字符串拼接、跨条目继承或复杂 TeX 解码。真实项目应优先使用项目集合的字面量导出，并核对导出条数。题名与 DOI 只用于书目定位，不是全文证据。

## 2 · 把记录写成背景，而非摘要拼贴

1. 先限定对象、条件和结局。不说“已有很多研究”，直接写读者需要知道的事实。
2. 把结果不同的两项研究放在一起。检查输入、参照、样本和测量尺度哪个真的不同；不能把方向差异直接归因于一个因素。
3. 缺口写成一个可被新数据推翻的问题。限定“本次已核对的研究”，并说明未覆盖哪些全文。
4. 成稿前逐句检查来源位置。Markdown 是工作底稿；引用键需按投稿系统转成正式引文。额外核对统计方法、偏倚、披露与利益冲突。

**示例文字（完全虚构）**：高信噪比时，两种尺寸下的位置误差相近（DEMO_A，图 2）。低信噪比时，最小目标的定位误差增大（DEMO_B，图 3）。两份报告同时改变了噪声与目标大小，因而无法判断哪个条件主导差异。下一步在相同图像中分别控制这两个因素。

<a id="editing"></a>

### 「大道至简」第二轮怎样核对证据

把原稿和精修稿放在一起，逐句检查。一个句子有两项发现时，分别追到各自的来源。文献结果按 `citekey` 和 `locator` 回看原文，对照 `finding` 和 `limit`。作者自己的结果对照相应图表或数据。解释、假设和拟开展的工作保留各自的语气，不写成已有发现。

核对样本、条件、比较对象、结局、方向和不确定性。保留数字、分母、单位、公式、引文键和定位，拆句时让引文跟着对应的论断。保留反例和适用边界，既不要把相关写成因果，也不要把有直接证据的结果改成含糊的推测。只核过证据表就说明核对范围，缺全文、缺定位或资料矛盾的地方在正文外标为待核，不补造来源。

**虚构练习**（见[合成项目](../examples/project.json)）

> 原稿　值得特别指出的是，在高信噪比模拟图中，平均定位误差增量的置信上限为 0.6 个原图像素（DEMO_A，p. 4, Fig. 2）。
>
> 精修　在高信噪比模拟图中，平均定位误差增量的置信上限为 0.6 个原图像素（DEMO_A，p. 4, Fig. 2）。

删掉开场白即可。写成“定位误差为 0.6 像素”会把增量的置信上限改成误差的点估计，还丢掉了信噪比条件和像素尺度。

## 3 · 从缺口到开题与基金

**开题**：`aims[]` 的每个目标填 `id`、关联问题 `question` 和 `objective`；另填 `method`、`comparator`、`outcome`、`decision`、`milestone`、`risk`、`fallback`。判断规则要提前说明什么结果会让你放弃原设想。不能以“没有显著差异”证明等效或非劣效；阈值须有领域依据，示例里的数值不是建议值。

**基金**：先看实际公告，再填 `funding.call`、官方 HTTPS `url`、核对日期 `checked`。每一条 `criteria[]` 写 `id`、`criterion`、条款定位 `locator`、目标 ID `aim`、负责人 `owner`、拟回应 `response` 和资源依据 `resources`。一项要求涉及多个目标时，按目标拆行。缺回应或资源时仅标“待补”，完整时也只标“待人工复核”。团队资历、伦理批准、预算与机构承诺必须由实际负责人确认。

英国申请可从 [UKRI 核心评审问题](https://www.ukri.org/apply-for-funding/develop-your-application/responsive-mode-opportunities-funding-service-core-application-section-questions-and-assessment/core-section-questions-and-how-they-will-be-assessed/) 和 [生成式 AI 政策](https://www.ukri.org/publications/generative-artificial-intelligence-in-application-and-assessment-policy/use-of-generative-artificial-intelligence-in-application-preparation-and-assessment/) 入手。Vision 重点解释为何值得做，Approach 说明如何完成和应对风险。具体要求随征集而异，程序不联网判断。其他资助机构请按实际规则重新录入，例如 [NIH 的申请分项说明](https://www.grants.nih.gov/grants-process/write-application/advice-on-application-sections)。

## 设计依据与可参考的项目

这些是概念对照和延伸阅读，代码与示例独立编写，不需要安装任何一个工具。没有把第三方仓库内容改标为本项目的 MIT 许可。

- [Cochrane Handbook, chapter 5](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05)：区分研究和报告的计数单位。是否同一研究须结合队列、机构、时间、设计和注册编号人工判断。
- [White 等，Campbell 证据与缺口图指南](https://doi.org/10.1002/cl2.1125)；[EviAtlas 原始论文](https://doi.org/10.1186/s13750-019-0167-1) 与 [R 项目](https://github.com/ESHackathon/eviatlas)：借鉴交叉展示已编码证据的思路。本项目输出项目级矩阵，不自称完成了系统性证据地图。
- [ASReview](https://github.com/asreview/asreview)：可选的上游筛选工具。排序不等于纳入决定，也不等于证据强度。
- [K-Dense research-grants](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/research-grants/SKILL.md) 与 [LaTeX-proposal](https://github.com/KWARC/LaTeX-proposal)：分别参考按评审要求组织目标、从一份工作计划派生交付清单的思路。后者为较早期工具，不能替代当期申请模板。
- [Better BibTeX 自动导出](https://retorque.re/zotero-better-bibtex/exporting/auto/)：建议只导出当前项目集合；本仓库不会向导出文件写回。
