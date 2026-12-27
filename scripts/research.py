#!/usr/bin/env python3
"""Offline: turn a project .bib and human-coded evidence into traceable research briefs."""
import argparse
import hashlib
import html
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

if __package__:
    from .bibliography import parse_bib
else:
    from bibliography import parse_bib

MODES = ("review", "background", "gap", "proposal", "grant")
KINDS = {"supports": "直接支持", "challenges": "直接反例", "indirect": "间接证据", "pending": "待核"}
LABEL = dict(zip(MODES, ("综述证据表", "研究背景", "证据缺口", "开题设计", "基金评审对照")))
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        check(key not in obj, f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def fields(obj, names, where):
    check(isinstance(obj, dict), f"{where}: expected an object")
    for k in names.split():
        check(isinstance(obj.get(k), str) and obj[k].strip(), f"{where}: missing {k}")


def rows(obj, name, required=False):
    data = obj.get(name, [])
    check(isinstance(data, list) and (data or not required), f"provide a list of {name}")
    return data


def index(data, required, name):
    by_id = {}
    for i, item in enumerate(data, 1):
        fields(item, "id " + required, f"{name}[{i}]")
        key = item["id"]
        check(ID.fullmatch(key) and key not in by_id, f"invalid/duplicate {name} id: {key}")
        by_id[key] = item
    return by_id


def check_date(value):
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value), f"expected YYYY-MM-DD: {value}")
    try:
        check(date.fromisoformat(value) <= date.today(), f"future check date: {value}")
    except ValueError as e:
        raise ValueError(f"expected a past or current YYYY-MM-DD date: {value}") from e


def bibliography(path):
    entries = parse_bib(path)
    check(entries, "no supported BibTeX entries found")
    refs = {}
    for entry in entries:
        key = entry["key"]
        check(key not in refs, f"duplicate citekey: {key}")
        check(entry["title"], f"missing title: {key}")
        # Never copy raw entries, attachment paths or private notes into the briefs.
        refs[key] = {k: entry[k] for k in ("title", "year", "doi")}
    return refs


def source_id(ref):
    text = ref["doi"] + "|" + re.sub(r"\s+", " ", ref["title"].casefold()).strip() + "|" + ref["year"]
    return "source:" + hashlib.sha256(text.encode()).hexdigest()[:20]


def starter(refs, title, claim, scope):
    return {"version": 1, "demo": any(k.startswith("DEMO_") for k in refs), "title": title, "scope": scope, "as_of": date.today().isoformat(),
            "questions": [{"id": "Q1", "claim": claim, "gap": ""}],
            "evidence": [{"question": "Q1", "citekey": key, "source_id": source_id(ref),
                          "source_title": ref["title"],
                          "study": "", "kind": "pending", "access": "metadata",
                          "locator": "", "finding": "", "limit": ""}
                         for key, ref in refs.items()],
            "aims": [], "funding": None}


def validate(data, refs, modes):
    fields(data, "title scope as_of", "project")
    check(type(data.get("version")) is int and data.get("version") == 1, "expected version: 1")
    check(isinstance(data.get("demo", False), bool), "demo must be a boolean")
    check_date(data["as_of"])
    questions = index(rows(data, "questions", True), "claim", "question")
    for q in questions.values():
        check(isinstance(q.get("gap", ""), str), f"{q['id']}: gap must be text")
    seen, by_doi = set(), {}
    for i, item in enumerate(rows(data, "evidence", True), 1):
        where = f"evidence[{i}]"
        fields(item, "question citekey kind access", where)
        q, key, kind = item["question"], item["citekey"], item["kind"]
        check(q in questions, f"{where}: unknown question {q}")
        check(key in refs, f"{where}: unknown citekey {key}")
        check(data.get("demo") or not key.startswith("DEMO_"), "remove demo sources first")
        doi = refs[key]["doi"]
        if doi:
            previous = by_doi.setdefault(doi, key)
            check(previous == key, f"{previous} and {key} share a DOI; reconcile report keys first")
        if not data.get("demo"):
            fields(item, "source_id", where)
        if "source_id" in item:
            check(item["source_id"] == source_id(refs[key]), f"{key}: source changed; recheck this row")
        check(kind in KINDS, f"{where}: unknown evidence kind")
        check(item["access"] in ("full_text", "abstract", "metadata"), f"{where}: invalid access")
        if kind != "pending":
            fields(item, "study locator finding limit", where)
            check(ID.fullmatch(item["study"]), f"{where}: invalid study id")
            check(item["access"] == "full_text", f"{where}: only full_text can be coded; use pending")
        else:
            # A provisional group is not a verified study. Never promote its text.
            check(isinstance(item.get("study", ""), str), f"{where}: invalid pending study")
        sig = (q, key, item.get("study", ""), kind, item.get("locator", "") if kind != "pending" else "")
        check(sig not in seen, f"duplicate observation: {where}")
        seen.add(sig)

    need_aims = bool({"grant", "proposal"}.intersection(modes))
    aims = index(rows(data, "aims", True) if need_aims else [],
                 "question objective method comparator outcome decision milestone risk fallback", "aim")
    for aim in aims.values():
        q = questions.get(aim["question"])
        check(q and q.get("gap", "").strip(), f"{aim['id']}: provide a question with an explicit gap")
    funding = data.get("funding")
    if "grant" in modes:
        fields(funding, "call url checked", "funding")
        check(data.get("demo") or "example.org" not in funding["url"], "use the actual call URL")
        check_date(funding["checked"])
        url = urlparse(funding["url"])
        check(url.scheme == "https" and url.hostname and not url.username and not url.password,
              "funding.url must be an HTTPS source without credentials")
        reqs = index(rows(funding, "criteria", True), "criterion locator aim owner", "criterion")
        for req in reqs.values():
            check(req["aim"] in aims, f"{req['id']}: unknown aim")
            for key in ("response", "resources"):
                check(isinstance(req.get(key, ""), str), f"{req['id']}: {key} must be text")
    return questions, aims


def summarize(questions, evidence):
    output = {}
    for qid in questions:
        records = [e for e in evidence if e["question"] == qid]
        verified = [e for e in records if e["kind"] != "pending"]
        groups = {kind: sorted({e["study"] for e in verified if e["kind"] == kind})
                  for kind in KINDS if kind != "pending"}
        pos, neg = groups["supports"], groups["challenges"]
        if pos and neg:
            status = "直接证据有分歧，需核对条件"
        elif pos:
            status = "有直接支持，需限定适用范围"
        elif neg:
            status = "有直接反例，需修订论断"
        elif groups["indirect"]:
            status = "只有间接证据"
        else:
            status = "未编码可用全文证据" if records else "尚未评估"
        pending = sorted({e["citekey"] for e in records if e["kind"] == "pending"})
        if pending:
            status += "；仍有待核报告"
        output[qid] = {
            "status": status, "reports": sorted({e["citekey"] for e in verified}),
            "studies": sorted({e["study"] for e in verified}), "pending_reports": pending,
            "by_kind": groups, "direct_studies": sorted(set(pos).union(neg)),
        }
    return output


def study_matrix(questions, evidence):
    """A study may answer multiple questions or have conflicting results."""
    cells = {}
    for row in evidence:
        if row["kind"] == "pending":
            continue
        questions_for_study = cells.setdefault(row["study"], {})
        kinds = questions_for_study.setdefault(row["question"], set())
        kinds.add(row["kind"])
    return {study: {q: [k for k in KINDS if k in qs.get(q, set())]
                    for q in questions} for study, qs in sorted(cells.items())}


def md(text):
    # Keep human input on one line; suppress raw HTML, embedded images and table breaks.
    text = html.escape(" ".join(str(text).split()), quote=False)
    return re.sub(r"([\\|*_\x60\[\]<>])", r"\\\1", text)


def clause(text):
    # The sentence around it already ends with its own full stop
    return md(str(text).strip().rstrip("。."))


def render(data, refs, mode, questions, aims, summary):
    title = md(data["title"])
    lines = [f"# {LABEL[mode]} · {title}", ""]
    if data.get("demo"):
        lines += ["> **合成示例**：文献、结果和申请要求均为虚构演示，不可引用或提交。", ""]
    lines += [f"范围：{md(data['scope'])}。截至 {data['as_of']}。", "",
              "仅汇总人工编码。直接证据按研究 ID 去重；报告按引用键统计。空白不等于全领域无人研究。", ""]
    if data.get("audience"):
        lines += [f"目标读者：{md(data['audience'])}。", ""]
    records = data["evidence"]
    active = {r["citekey"] for r in records}
    unused = sorted(set(refs) - active)
    if unused:
        lines += [f"项目书目中另有 {len(unused)} 条未编码，未纳入下列统计。", ""]
    if mode in ("review", "gap"):
        lines += ["| 问题 | 已编码报告 | 研究 | 直接支持 | 直接反例 | 间接 | 待核报告 | 判断 |",
                  "|---|---:|---:|---:|---:|---:|---:|---|"]
        for q, s in summary.items():
            counts = [s["reports"], s["studies"], *s["by_kind"].values(), s["pending_reports"]]
            lines.append(f"| {q} | " + " | ".join(str(len(v)) for v in counts) + f" | {s['status']} |")
        lines += ["", "同一研究可同时有不同方向的结果，也可回答多个问题。各列不能相加，方向票数不代表效应大小或质量。", ""]
    if mode == "gap":
        matrix = study_matrix(questions, records)
        if matrix:
            lines += ["### 同一研究回答了哪些问题？", "",
                      "“未编码”只描述本表，不能当作阴性结果。待核记录不进入这张表。", "",
                      "| 研究 | " + " | ".join(questions) + " |",
                      "|---|" + "---|" * len(questions)]
            for study, cells in matrix.items():
                labels = ["、".join(KINDS[k] for k in ks) or "未编码" for ks in cells.values()]
                lines.append(f"| {md(study)} | " + " | ".join(labels) + " |")
            lines.append("")
    for qid, q in questions.items():
        s = summary[qid]
        lines += [f"## {qid} · 待检验论断：{md(q['claim'])}", "", f"**{s['status']}。**", ""]
        rows_q = [r for r in records if r["question"] == qid]
        for kind, label in KINDS.items():
            subset = [r for r in rows_q if r["kind"] == kind]
            if not subset:
                continue
            if mode == "background":
                lines += [f"### {label}", ""]
            for r in subset:
                ref = md(r["citekey"])
                if kind == "pending":
                    lines.append(f"- **待核** · {ref}（{r['access']}），不计入结论。")
                elif mode == "background":
                    lines.append(f"{md(r['finding'])}（{ref}，{md(r['locator'])}）。"
                                 f"适用边界：{clause(r['limit'])}。")
                else:
                    lines.append(f"- **{label}** · {md(r['study'])} / {ref} / {md(r['locator'])}："
                                 f"{clause(r['finding'])}。限制：{clause(r['limit'])}。")
            lines.append("")
        lines += ["**作者提出的缺口（待确认）**：" + md(q.get("gap", "").strip() or "待界定"), ""]
        if mode == "gap":
            if s["pending_reports"]:
                lines.append("下一步：先找待核全文、记录页码并重新判断。")
            if not s["direct_studies"]:
                lines.append("下一步：补检直接测量相同对象、条件和结局的研究，记录检索范围。")
            if s["by_kind"]["challenges"]:
                lines.append("下一步：逐条对照反例的样本、参照标准和测量尺度，再决定是否缩小论断。")
            if s["direct_studies"] and not s["by_kind"]["challenges"] and not s["pending_reports"]:
                lines.append("下一步：主动补检反例，核对偏倚和可推广范围。")
            lines.append("")
    if mode in ("proposal", "grant"):
        lines += ["## 拟开展的工作（不是已有结果）", ""]
        for q in sorted(set(questions) - {a["question"] for a in aims.values()}):
            lines += [f"尚未对应研究目标：{q}。请确认是否保留为背景问题。", ""]
        for aid, a in aims.items():
            lines += [f"### {aid} ← {a['question']} · {md(a['objective'])}", "",
                      f"- 方法：{clause(a['method'])}；对照：{clause(a['comparator'])}。",
                      f"- 主要结局：{clause(a['outcome'])}；判断规则：{clause(a['decision'])}。",
                      f"- 里程碑：{clause(a['milestone'])}。",
                      f"- 风险：{clause(a['risk'])}；备选方案：{clause(a['fallback'])}。", ""]
    if mode == "grant":
        f = data["funding"]
        lines += [f"## 评审要求 · {md(f['call'])}", "",
                  f"申请人记录的来源：{md(f['url'])}（{f['checked']}）。未联网核验条款，非合规认证。", "",
                  "| 评审问题 / 位置 | 目标 | 拟回应 | 资源与理由 | 负责人 | 状态 |",
                  "|---|---|---|---|---|---|"]
        for c in f["criteria"]:
            values = [md(c.get(k, "")) for k in ("response", "resources")]
            status = "待人工复核" if all(values) else "待补"
            lines.append(f"| {c['id']} · {md(c['criterion'])} / {md(c['locator'])} | {c['aim']} | "
                         f"{values[0] or '待填写'} | {values[1] or '待填写'} | {md(c['owner'])} | {status} |")
        used = {c["aim"] for c in f["criteria"]}
        for aid in sorted(set(aims) - used):
            lines.extend(["", f"待补：{aid} 尚未对应评审要求。"])
        lines += ["", "提交前：核对实际公告、资格与截止日、伦理和数据计划、团队承诺、预算依据及 AI 使用披露。", ""]
    lines += ["## 来源索引", ""]
    for key in sorted(active):
        ref = refs[key]
        lines.append("- " + " · ".join(md(x) for x in [key, ref["title"], ref["year"], ref["doi"]] if x))
    return "\n".join(lines) + "\n"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def export(data, refs, modes, out, *, save_project=False):
    questions, aims = validate(data, refs, modes)
    summary = summarize(questions, data["evidence"])
    files = {mode + ".md": render(data, refs, mode, questions, aims, summary) for mode in modes}
    used = {e["citekey"] for e in data["evidence"]}
    files["evidence-map.json"] = encode({
        "version": 1, "demo": data.get("demo", False), "as_of": data["as_of"], "scope": data["scope"],
        "summary": summary, "uncoded_citekeys": sorted(set(refs) - used),
        "study_by_question": study_matrix(questions, data["evidence"]),
        "sources": {k: refs[k] for k in sorted(used)}, "questions": data["questions"],
        "observations": [{k: e[k] for k in (("question", "citekey", "kind", "access")
                          if e["kind"] == "pending" else
                          ("question", "citekey", "kind", "access", "study", "locator", "finding", "limit"))}
                         for e in data["evidence"]],
    })
    if save_project:
        files["project.json"] = encode(data)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    created = []
    try:
        for name, content in files.items():
            path = out / name
            with path.open("x", encoding="utf-8") as handle:
                created.append(path)
                handle.write(content)
    except BaseException:
        # Only remove files created successfully by this invocation.
        for path in created:
            path.unlink(missing_ok=True)
        try:
            out.rmdir()
        except OSError:
            pass
        raise
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bib", type=Path, required=True, help="Better BibTeX project export")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", type=Path, help="create a new pending-only JSON ledger")
    group.add_argument("--project", type=Path, help="existing reviewed JSON ledger")
    parser.add_argument("--title", help="short project name for --init")
    parser.add_argument("--claim", help="a claim to evaluate for --init")
    parser.add_argument("--scope", help="source, search window and scope for --init")
    parser.add_argument("--out-dir", type=Path, help="new private output directory")
    parser.add_argument("--mode", choices=MODES + ("all",), default="review")
    args = parser.parse_args()
    try:
        refs = bibliography(args.bib)
        if args.init:
            check(args.title and args.claim and args.scope, "--init requires --title, --claim, --scope")
            check(not args.out_dir, "--init writes one file; omit --out-dir")
            data = starter(refs, args.title, args.claim, args.scope)
            args.init.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with args.init.open("x", encoding="utf-8") as handle:
                handle.write(encode(data))
            print(f"Created {args.init}: {len(refs)} pending reports, no findings inferred.")
        else:
            check(args.out_dir, "provide --out-dir for a new folder")
            data = json.loads(args.project.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
            modes = MODES if args.mode == "all" else (args.mode,)
            total = export(data, refs, modes, args.out_dir)
            print(f"Wrote {total} private files to {args.out_dir}; no Zotero writes.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
