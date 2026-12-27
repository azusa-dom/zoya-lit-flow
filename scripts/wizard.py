#!/usr/bin/env python3
"""A local, guided evidence-to-research session. Nothing is saved until approved."""
import argparse
import os
import sys
import unicodedata
from pathlib import Path

if __package__:
    from . import research
else:
    import research

BACK, SKIP = ":back", ":skip"
MODES = ("background", "gap", "proposal", "grant")
MODE_HELP = "1 研究背景  2 证据缺口  3 开题  4 基金申请"


class Cancelled(Exception):
    pass


class Back(Exception):
    pass


class Wizard:
    def __init__(self, source=input, output=print):
        self.input = source
        # Sources and replies may contain terminal controls; render them as plain text.
        self.say = lambda msg: output("".join(
            c if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf") else " "
            for c in msg))
        self.values = {}
        self.refs, self.ledger, self.aims, self.criteria = {}, [], [], []
        self.funding = {}
        self.mode = ""
        self.saved = 0
        self.return_to = 1
        self._bib_candidate = None

    def ask(self, prompt, default=None, optional=False):
        hint = (f" [{default}]" if default else "") + ("（可 :skip）" if optional else "")
        while True:
            value = self.input(prompt + hint + "：").strip()
            if value == ":cancel":
                raise Cancelled
            if value == BACK:
                raise Back
            if value == SKIP and optional:
                return ""
            if value.startswith(":"):
                self.say("可用指令：:back 返回、:cancel 取消；只有标明可跳过的问题支持 :skip。")
                continue
            if value:
                return value
            if default:
                return default
            self.say("这里需要填写；也可以 :back 或 :cancel。")

    def form(self, prompts, values):
        """Back revisits the previous field. Values are committed only on completion."""
        d = dict(values)
        i = 0
        while i < len(prompts):
            key, label, optional, parse = prompts[i]
            try:
                v = self.ask(label, d.get(key), optional)
                if parse and v:
                    v = parse(v)
                d[key] = v
            except Back:
                if i == 0:
                    raise
                i -= 1
            except ValueError as exc:
                self.say(str(exc))
            else:
                i += 1
        return d

    @staticmethod
    def choose(value, options):
        if value not in options:
            raise ValueError("请选择已列出的选项：" + "、".join(options))
        return value

    def setup(self):
        prompts = [
            ("mode", MODE_HELP, False, lambda s: self.choose(s, ("1", "2", "3", "4"))),
            ("title", "项目标题", False, None),
            ("claim", "这次要核对哪一个具体的研究问题或可被反驳的论断？", False, None),
            ("audience", "读者是谁（导师、答辩委员会、基金评审等）？", False, None),
            ("scope", "这批证据覆盖哪些资料、日期、对象或纳入条件？", False, None),
            ("bib", "项目级 UTF-8 .bib 文件路径（不读取整个 Zotero 库）", False, self.load_bib),
        ]
        tentative = self.form(prompts, self.values)
        # load_bib stages a candidate. Do not mutate references while the user is
        # still answering or if they decline to replace the evidence.
        refs = self._bib_candidate
        new_mode = MODES[int(tentative["mode"]) - 1]
        changed = any(r["citekey"] not in refs or
                      r["source_id"] != research.source_id(refs[r["citekey"]])
                      for r in self.ledger)
        incompatible = (self.values.get("claim") != tentative["claim"] or
                        self.values.get("scope") != tentative["scope"] or changed)
        if self.ledger and incompatible:
            self.say(f"这个修改会重置 {len(self.ledger)} 条证据和现有计划。旧判断不能沿用于新问题或不同来源。")
            try:
                approve = self.ask("确认重置并继续请输入 yes；保留原问题及证据请输入 no")
            except Back:
                approve = "no"
            if approve != "yes":
                self.say("已保留原问题、证据和计划。")
                return self.return_to
            self.ledger, self.aims, self.criteria, self.funding = [], [], [], {}
            tentative.pop("gap", None)
        self.values, self.refs, self.mode = tentative, refs, new_mode

    def load_bib(self, value):
        try:
            path = Path(value).expanduser().resolve()
            refs = research.bibliography(path)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"无法读取指定书目：{exc}") from exc
        self._bib_candidate = refs
        return str(path)

    def show_entries(self, text=""):
        found = [(k, v["title"]) for k, v in self.refs.items()
                 if text.casefold() in (k + " " + v["title"]).casefold()]
        self.say(f"匹配 {len(found)} 条（最多显示 12 条；可再缩小关键词）：")
        for k, title in found[:12]:
            self.say(f"  {k}  ·  {title}")

    def observation(self, key, old=None):
        item = {"question": "Q1", "citekey": key, "source_id": research.source_id(self.refs[key]),
                "kind": "pending", "access": "metadata"}
        item.update(old or {})
        item = self.form([
            ("access", "你核对了什么？metadata 书目 / abstract 摘要 / full_text 全文",
             False, lambda s: self.choose(s, ("metadata", "abstract", "full_text")))
        ], item)
        if item["access"] == "full_text":
            kinds = tuple(research.KINDS)
            try:
                item = self.form([
                    ("kind", "这篇是什么证据？supports 支持 / challenges 反例 / indirect 间接 / pending 未定",
                     False, lambda s: self.choose(s, kinds))
                ], item)
            except Back:
                return self.observation(key, item)
        else:
            item["kind"] = "pending"
            self.say("仅有书目/摘要，保留为待核；不会进入方向计数。")
        if item["kind"] != "pending":
            def study_id(val):
                if not research.ID.fullmatch(val.strip()):
                    raise ValueError("研究 ID 请用字母、数字、下划线或连字符，如 S01。")
                return val

            try:
                item = self.form([
                    ("study", "研究 ID（同一研究的多份报告用同一个 ID）", False, study_id),
                    ("locator", "原文位置（页、图、表或章节）", False, None),
                    ("finding", "实际观察到了什么（数字注意分母和单位）？", False, None),
                    ("limit", "什么条件不适用或没有被测量？", False, None),
                ], item)
            except Back:
                return self.observation(key, item)
        else:
            for k in ("study", "locator", "finding", "limit"):
                item.pop(k, None)
        return item

    def show_ledger(self):
        for i, row in enumerate(self.ledger, 1):
            self.say(f"  {i}. {row['citekey']} · {research.KINDS[row['kind']]} · "
                     f"{row.get('study', '待核')} · {row.get('locator', '无定位')}")
        if not self.ledger:
            self.say("  尚无记录。请至少选择一个来源，即使它还待核。")

    def evidence(self):
        self.say("\n2 / 4 · 选择证据。不同报告可能是同一研究；不要把搜索未命中写成领域空白。")
        self.show_entries()
        while True:
            answer = self.ask("输入 citekey 录入；?关键词 查找；list 查看；edit 序号 / del 序号 调整；done 下一步")
            if answer == "list":
                self.show_ledger()
            elif answer == "done":
                if self.ledger:
                    return
                self.say("至少录入一条来源；可以标为待核。")
            elif answer.startswith("?"):
                self.show_entries(answer[1:].strip())
            elif answer.startswith(("edit ", "del ")):
                op, i = answer.split(None, 1)
                if not i.isdecimal() or not 1 <= int(i) <= len(self.ledger):
                    self.say("找不到该序号，输入 list 查看。")
                    continue
                n = int(i) - 1
                if op == "del":
                    self.ledger.pop(n)
                else:
                    try:
                        if self.keep(self.observation(self.ledger[n]["citekey"], self.ledger[n]), ignore=n):
                            self.say("已更新本次会话中的记录。")
                    except Back:
                        self.say("保留原记录。")
            elif answer in self.refs:
                try:
                    if self.keep(self.observation(answer)):
                        self.say("已暂存在本次会话里。")
                except Back:
                    self.say("未添加这条记录。")
            else:
                self.say("未找到引用键。用 ?关键词 查看可用来源。")

    def keep(self, row, ignore=None):
        def signature(r):
            return tuple(r.get(k) for k in ("citekey", "kind", "study", "locator"))

        if any(
            signature(r) == signature(row) for i, r in enumerate(self.ledger) if i != ignore
        ):
            self.say("这条观察已存在，可用 edit 修改。")
            return False
        doi = self.refs[row["citekey"]]["doi"]
        if doi and any(self.refs[r["citekey"]]["doi"] == doi and row["citekey"] != r["citekey"]
                       for i, r in enumerate(self.ledger) if i != ignore):
            self.say("另一引用键已记录相同 DOI。先核对别名，只保留同一报告的一个引用键。")
            return False
        if ignore is None:
            self.ledger.append(row)
        else:
            self.ledger[ignore] = row
        return True

    def stage_three(self):
        self.say("\n3 / 4 · 写清证据边界和下一步。这里填的是计划，不是研究结果。")
        s = research.summarize(["Q1"], self.ledger)["Q1"]
        self.say(f"当前判断：{s['status']}。已编码 {len(s['reports'])} 份报告，"
                 f"{len(s['studies'])} 个研究 ID；待核 {len(s['pending_reports'])} 份。")
        self.values["gap"] = self.ask("在这批材料里，还欠缺哪种直接证据？", self.values.get("gap"),
                                      self.mode == "background")
        if self.mode not in ("proposal", "grant"):
            return
        self.aims = self.records("研究目标", "A", self.aims, [
            ("objective", "拟检验什么", False, None),
            ("method", "准备用什么方法", False, None),
            ("comparator", "对照或参照标准是什么", False, None),
            ("outcome", "主要结局是什么", False, None),
            ("decision", "什么结果支持你的判断？什么结果会让你改主意", False, None),
            ("milestone", "何时完成什么里程碑", False, None),
            ("risk", "最可能在哪一步失败", False, None),
            ("fallback", "失败后的备选方案", False, None),
        ], question="Q1")
        if self.mode != "grant":
            return
        def https(v):
            from urllib.parse import urlparse
            u = urlparse(v)
            if u.scheme != "https" or not u.hostname or u.username or u.password:
                raise ValueError("请粘贴无登录信息的 HTTPS 征集页。")
            return v
        def aim_id(v):
            return self.choose(v, tuple(a["id"] for a in self.aims))

        self.say("基金模式需要真实征集要求。没有确定基金时，请返回选择开题，不虚构要求。")
        old_call = self.funding.get("call"), self.funding.get("url")
        self.funding = self.form([
            ("call", "基金/具体征集名称", False, None),
            ("url", "实际征集官方网页（仅记录，不联网）", False, https),
            ("checked", "你核对公告的日期 YYYY-MM-DD", False, self.date_string),
        ], self.funding)
        if old_call[0] and old_call != (self.funding["call"], self.funding["url"]):
            self.say("基金征集已修改，请重新确认该征集的评审要求。")
            self.criteria = []
        self.criteria = self.records("评审要求", "C", self.criteria, [
            ("criterion", "哪一条评审要求", False, None),
            ("locator", "在公告哪一节或哪一页", False, None),
            ("aim", "对应哪个目标 ID", False, aim_id),
            ("response", "打算怎样回应", True, None),
            ("resources", "资源/预算依据是什么（未定可跳过）", True, None),
            ("owner", "谁负责核实这一项", False, None),
        ])

    @staticmethod
    def date_string(v):
        research.check_date(v)
        return v

    def records(self, name, prefix, draft, prompts, **extra):
        # Use IDs for selection, so deletion never renumbers an existing reference.
        saved = list(draft)
        while True:
            self.say(name + "：" + ("，".join(a["id"] + " " + a[prompts[0][0]]
                                          for a in saved) if saved else "尚未录入"))
            op = self.ask("new 新增；edit ID 修改；del ID 移除；done 下一步",
                          "done" if saved else "new")
            if op == "done" and saved:
                return saved
            if op == "new":
                idx = max([int(a["id"][1:]) for a in saved] or [0]) + 1
                new = {"id": f"{prefix}{idx}", **extra}
                try:
                    saved.append(self.form(prompts, new))
                except Back:
                    self.say("未加入该项。")
            elif op.startswith(("edit ", "del ")):
                verb, item_id = op.split(None, 1)
                idx = next((i for i, item in enumerate(saved) if item["id"] == item_id), None)
                if idx is None:
                    self.say("找不到该 ID。")
                elif verb == "del":
                    if prefix == "A" and any(c["aim"] == item_id for c in self.criteria):
                        self.say("已有评审要求关联此目标。请先改评审要求的关联，再移除目标。")
                    else:
                        saved.pop(idx)
                else:
                    try:
                        saved[idx] = self.form(prompts, saved[idx])
                    except Back:
                        self.say("保留原内容。")
            else:
                self.say(f"请先录入至少一项{name}。")

    def verify(self):
        self.say("\n4 / 4 · 预览。还没有写入任何文件。")
        self.say(f"{research.LABEL[self.mode]} · {self.values['title']} · 读者：{self.values['audience']}")
        self.say(f"论断：{self.values['claim']}")
        self.say(f"范围：{self.values['scope']}")
        if self.values.get("gap"):
            self.say(f"缺口：{self.values['gap']}")
        self.show_ledger()
        if self.mode in ("proposal", "grant"):
            for a in self.aims:
                self.say(f"  {a['id']} · {a['objective']} → {a['outcome']}（{a['decision']}）")
        if self.mode == "grant":
            self.say(f"征集：{self.funding['call']}；评审要求：{len(self.criteria)}")
            for c in self.criteria:
                self.say(f"  {c['id']} → {c['aim']} · "
                         + ("待人工复核" if c["resources"] and c["response"] else "待补"))
        while True:
            answer = self.ask("选择：full 看全文；setup 改信息；evidence 改证据；plan 改下一步；save 选择保存目录")
            if answer in ("setup", "evidence", "plan"):
                return {"setup": 0, "evidence": 1, "plan": 2}[answer]
            if answer == "full":
                d = self.project()
                try:
                    qs, aims = research.validate(d, self.refs, (self.mode,))
                    self.say(research.render(d, self.refs, self.mode, qs, aims,
                                             research.summarize(qs, self.ledger)))
                except ValueError as exc:
                    self.say(f"请先修订：{exc}")
                continue
            if answer != "save":
                self.say("请选择 full、setup、evidence、plan 或 save。")
                continue
            try:
                target = self.ask("保存到新目录（不要选择公共位置）", self.values.get("target"))
            except Back:
                continue
            target = Path(target).expanduser()
            try:
                path = target.resolve()
            except (OSError, RuntimeError, ValueError) as exc:
                self.say(f"无效的输出位置：{exc}")
                continue
            self.values["target"] = str(path)
            if os.path.lexists(target) or path.exists():
                self.say("目录已存在，不能覆盖；请选择新目录。")
                continue
            try:
                approve = self.ask(f"文件才会写入 {path}。确定则键入 yes；不确定键入 no 或 :back")
            except Back:
                continue
            if approve == "no":
                continue
            if approve != "yes":
                self.say("未确认，什么都没写。")
                continue
            d = self.project()
            try:
                self.saved = research.export(d, self.refs, (self.mode,), path, save_project=True)
            except (OSError, ValueError) as exc:
                self.say(f"未完成导出：{exc}")
                continue
            self.say(f"已写入 {self.saved} 个文件：{path}。没有连接 Zotero 或上传资料。")
            return 4

    def project(self):
        demo = any(k.startswith("DEMO_") for k in self.refs)
        return dict(
            version=1, demo=demo, title=self.values["title"], scope=self.values["scope"],
            audience=self.values["audience"], as_of=research.date.today().isoformat(),
            questions=[{"id": "Q1", "claim": self.values["claim"], "gap": self.values.get("gap", "")}],
            evidence=self.ledger, aims=self.aims if self.mode in ("proposal", "grant") else [],
            funding={**self.funding, "criteria": self.criteria} if self.mode == "grant" else None,
        )

    def run(self):
        self.say("zoya-lit-flow · 引导模式\n一次回答一项。:back 返回；:cancel 退出；可选项用 :skip。"
                 "\n直到你在最后键入 yes 才保存。不联网，不改 Zotero。")
        steps = (self.setup, self.evidence, self.stage_three, self.verify)
        i = 0
        try:
            while i < len(steps):
                try:
                    nxt = steps[i]()
                except Back:
                    if i == 1:
                        self.return_to = 1
                    target = self.return_to if i == 0 and self.values else max(i - 1, 0)
                    i = target
                else:
                    if nxt == 0 and i != 0:
                        self.return_to = i
                    i = i + 1 if nxt is None else nxt
        except (Cancelled, EOFError, KeyboardInterrupt):
            self.say("\n已退出。没有写入项目文件。")
            return 2
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    sys.exit(Wizard().run())


if __name__ == "__main__":
    main()
