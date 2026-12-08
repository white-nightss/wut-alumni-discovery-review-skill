#!/usr/bin/env python3
"""Evaluate attributed evidence and export the two corresponding alumni tables."""

import argparse
from collections import Counter
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from review_rules import decide

BOOK_EVIDENCE = {"official", "publisher", "attributed_body", "verified_local"}
PUBLIC_EVIDENCE = BOOK_EVIDENCE - {"verified_local"}
LEVELS = {"township_deputy": -1, "township_head": 0, "county_deputy": 1, "county_head": 2, "bureau_deputy": 3,
          "bureau_head": 4, "provincial_deputy": 5, "provincial_head": 6,
          "national_deputy": 7, "national_head": 8}
TRACKS = {"政界", "商界", "学界"}
ROLE_STATES = {"current", "historical", "unknown", "award"}
AFFILIATION_STATES = {"confirmed", "credible_incomplete", "absent", "conflict", "unverified"}
COLORS = {"accepted": "F1F6FA", "yellow": "FFF1BF", "red": "FBDCDD"}
ISSUES = {
    "education": "毕业、学历或专业待核",
    "birth": "出生资料冲突",
    "location": "实际任职地待核",
    "retirement": "退休或返聘状态待核",
    "other": "达标职务以外有实质疑点",
}
HEADERS = [
    "数据库ID", "类别", "姓名", "性别", "生日", "所在地", "工作单位", "职位/职务",
    "毕业年份", "学历", "学院", "专业", "资料来源", "补充资料", "是否双开",
    "是否退休", "身份证号", "推荐类别", "备注",
]
FIELDS = {
    "数据库ID": "source_record_id", "性别": "sex", "生日": "birthday", "所在地": "location",
    "毕业年份": "graduation_year", "学历": "education", "学院": "department",
    "专业": "major", "推荐类别": "recommendation",
}
ROLE_TEXT = re.compile(r"董事长|总经理|总裁|CEO|首席执行官|行长|财务负责人|首席财务官|财务总监|总会计师|执行董事", re.I)
OPTIONAL_ROLE_TEXT = re.compile(
    r"董事会秘书|总工程师|总监|总审计师|首席科学家|首席技术官|\bCTO\b|总编辑|总法律顾问|首席合规官|总经理助理",
    re.IGNORECASE,
)
POSITION_PLACEHOLDER = re.compile(
    r"[-—–/？?·.\s]+|无|暂无|待核|待核验|待确认|待补充|未知|不详|未公开|未查到|领导职务|N/?A|NULL",
    re.IGNORECASE,
)


def txt(value):
    return value.strip() if isinstance(value, str) else ""


def position_title(value):
    title = txt(value)
    return "" if POSITION_PLACEHOLDER.fullmatch(title) else title


def public_url(value):
    p = urlsplit(txt(value))
    return p.scheme in {"http", "https"} and p.hostname and not p.username


def evidence_map(record):
    items = record.get("evidence", [])
    if not isinstance(items, list):
        raise ValueError("evidence must be an array")
    result = {}
    for e in items:
        k, kind, quote = txt(e.get("id")), txt(e.get("kind")), txt(e.get("quote"))
        if not k or k in result or not quote or len(quote) > 450:
            raise ValueError("evidence needs a unique id and a short nonempty quote")
        if kind not in BOOK_EVIDENCE | {"search_snippet"}:
            raise ValueError("unknown evidence kind")
        if kind != "verified_local" and not public_url(e.get("url")):
            raise ValueError("public evidence requires a public HTTP(S) URL")
        if kind == "verified_local" and e.get("url"):
            raise ValueError("local evidence must not expose a URL or file path")
        result[k] = e
    return result


def referred(refs, evidence, allowed=BOOK_EVIDENCE):
    if not isinstance(refs, list) or any(k not in evidence for k in refs):
        raise ValueError("unknown evidence reference")
    return [evidence[k] for k in refs if evidence[k]["kind"] in allowed]


def role_outcome(record, refs, status_info, as_of):
    role = record.get("role", {})
    title = position_title(role.get("title"))
    status = role.get("status")
    track = record["group"]
    if status not in ROLE_STATES:
        raise ValueError("unknown appointment status")
    proof = referred(role.get("evidence", []), refs, PUBLIC_EVIDENCE)
    if track == "学界":
        award = position_title(role.get("national_award"))
        award_evidence = referred(role.get("award_evidence", []), refs, PUBLIC_EVIDENCE)
        if role.get("award_status") == "unmet" and title and proof:
            return "excluded_role", "现有资料证实仅有常规或地方级学界头衔"
        if not (award and award_evidence and role.get("award_status") == "verified"):
            return "unverified_role", "未证实本人获授合格国家级头衔"
        if not title or not proof:
            return "verified", award
        return "verified", title if title == award or title.startswith(award + "、") else award + "、" + title
    if not title or not proof:
        return "unverified_role", "没有可归于本人具体职位的可读来源"
    if status == "historical":
        return "excluded_role", "仅证实历史职务"
    if status != "current":
        return "unverified_role", "现任状态未获证"
    start, end = (role.get(key) for key in ("term_start", "term_end"))
    if start is not None or end is not None:
        term_evidence = referred(role.get("term_evidence", []), refs, PUBLIC_EVIDENCE)
        if not term_evidence:
            return "unverified_role", "任职起止时间没有可核实的公开依据"
        try:
            if any(value is not None and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
                   for value in (start, end)):
                raise ValueError
            start, end = (date.fromisoformat(value) if value is not None else None for value in (start, end))
        except (TypeError, ValueError) as exc:
            raise ValueError("term_start and term_end must use YYYY-MM-DD") from exc
        if start and end and end < start:
            raise ValueError("term_end precedes term_start")
        if end and as_of > end:
            return "excluded_role", "已超过可核实的任职期限"
        if start and as_of < start:
            return "excluded_role", "任职在复核日尚未生效"
    job_review = status_info.get("job_review")
    if job_review in {"material_conflict", "ended_without_successor"}:
        return "unverified_role", "资料无法确认据以准入的职位仍由本人担任"
    if track == "政界":
        level = LEVELS.get(role.get("level"))
        source = referred(role.get("level_evidence", []), refs, PUBLIC_EVIDENCE)
        if role.get("leadership") is False:
            return "excluded_role", "只有个人职级、资格或非领导身份"
        if not (role.get("leadership") is True and role.get("province") and level is not None and source):
            return "unverified_role", "岗位层次、辖区或实职性质未获证"
        is_hubei = role["province"] in {"湖北", "湖北省"}
        if level < 1:
            return "excluded_role", "低于县处级副职"
        if level < 3:
            if not is_hubei:
                return "excluded_role", "湖北省外领导实职未达副厅"
            if role.get("local_principal") is False:
                return "excluded_role", "湖北处级岗位不属地方党委政府班子领导"
            if role.get("local_principal") is not True:
                return "unverified_role", "未证实湖北处级岗位属于地方党委政府班子"
        return "verified", title

    scope = role.get("corporate_scope")
    if scope in {"branch", "department", "project", "ordinary_board", "shareholder", "advisor"}:
        return "excluded_role", "没有符合门槛的独立公司层面经营管理岗位"
    scope_proof = referred(role.get("scope_evidence", []), refs, PUBLIC_EVIDENCE)
    if scope != "company" or not scope_proof:
        return "unverified_role", "公司层面管理职责未获证"
    operative_title = re.sub(r"(?:独立)?非执行董事|独立董事", "", title)
    if "执行董事" in operative_title and not ROLE_TEXT.search(operative_title.replace("执行董事", "")):
        if role.get("operating_management") is not True:
            return "unverified_role", "单列执行董事的实际经营职责未获证"
    if not ROLE_TEXT.search(operative_title):
        if not (OPTIONAL_ROLE_TEXT.search(operative_title) and role.get("senior_management") is True):
            if role.get("senior_management") is False:
                return "excluded_role", "不是公司层面高级管理人员"
            return "unverified_role", "岗位名称不足以证明公司级高管"
    return "verified", title


def optional_issues(record, refs):
    issues = []
    for item in record.get("issues", []):
        kind, basis = item.get("kind"), txt(item.get("basis"))
        if kind not in ISSUES or not basis:
            raise ValueError("manual-review items must specify an independent issue and its grounds")
        referred(item.get("evidence", []), refs)
        issues.append((kind, basis))
    return issues


def status_from_review(data, refs, role, as_of):
    outcome = dict(data, role_gate="verified", eligibility="confirmed", positions=[role])
    for field, flag in [("last_job", "last_job_end_verified"), ("retirement", "retirement_confirmed"),
                        ("death", "death_confirmed"), ("case", "case_confirmed")]:
        if outcome.get(flag):
            items = referred(outcome.pop(field + "_evidence", []), refs, PUBLIC_EVIDENCE)
            if not items:
                raise ValueError(f"{field} requires attributable public evidence")
            outcome[field + "_source"] = items[0]["url"]
    return decide(outcome, as_of)


def review_record(record, as_of):
    pid, name, unit = (txt(record.get(k)) for k in ("person_id", "name", "unit"))
    if not (pid and name and unit and txt(record.get("institution_id")) and record.get("group") in TRACKS):
        raise ValueError("person_id, name, institution_id, unit and a supported group are required")
    refs = evidence_map(record)
    affiliated = record.get("affiliation", {})
    same = record.get("identity", {})
    admitted = {"person_id": pid, "institution_id": record["institution_id"],
                "group": record["group"], "name": name, "unit": unit}
    if record.get("scope") == "outside":
        return {**admitted, "outcome": "excluded_scope", "reason": "任职机构超出研究范围"}
    if record.get("scope") != "confirmed":
        return {**admitted, "outcome": "unverified_scope", "reason": "未核实归属种子机构"}
    if same.get("status") != "confirmed" or not referred(same.get("evidence", []), refs, PUBLIC_EVIDENCE):
        return {**admitted, "outcome": "unverified_identity", "reason": "同人公开证据不足"}
    alumni_status = affiliated.get("status")
    if alumni_status not in AFFILIATION_STATES:
        raise ValueError("unknown affiliation status")
    if alumni_status in {"absent", "conflict"}:
        proof = referred(affiliated.get("evidence", []), refs)
        return {**admitted, "outcome": "excluded_alumni" if proof else "unverified_alumni",
                "reason": "校友关联有反证" if proof else "反证未取得可用来源"}
    status_info = record.get("retirement", {})
    if not isinstance(status_info, dict):
        raise ValueError("retirement must be an object")
    role_state, role_text = role_outcome(record, refs, status_info, as_of)
    if role_state != "verified":
        return {**admitted, "outcome": role_state, "reason": role_text}
    if alumni_status == "unverified" or not referred(affiliated.get("evidence", []), refs):
        return {**admitted, "outcome": "unverified_alumni", "reason": "缺可信校友关联"}
    duplicate = record.get("duplicate", {})
    if duplicate.get("status") == "confirmed":
        if not (txt(duplicate.get("reference_id")) and referred(duplicate.get("evidence", []), refs)):
            raise ValueError("an existing-person match requires a reference id and evidence")
        return {**admitted, "outcome": "already_listed", "reason": "独立既有基线中的可证实同人"}
    issues = optional_issues(record, refs)
    if alumni_status == "credible_incomplete":
        issues.insert(0, ("education", txt(affiliated.get("basis")) or ISSUES["education"]))
    flags = status_from_review(status_info, refs, role_text, as_of)
    if flags["deceased"] and record["group"] != "学界":
        return {**admitted, "outcome": "excluded_role", "reason": "已证实逝世，无达标现任职务"}
    for reason in flags["review_reasons"]:
        if reason == "末任已结束，现职待核":
            continue
        issues.append(("status", reason))
    reasons = list(dict.fromkeys(reason for _, reason in issues))
    fill = "red" if flags["deceased"] or flags["case_flag"] == "是" else "yellow" if reasons else "accepted"
    documents = list(dict.fromkeys(e["url"] for e in refs.values() if e["kind"] in PUBLIC_EVIDENCE))
    return {**admitted, "outcome": "review" if fill != "accepted" else "accepted",
            "position": role_text, "fill": fill, "reasons": reasons, "urls": documents,
            "retirement": flags["retirement"], "case": flags["case_flag"], "case_stage": flags["case_stage"],
            "fields": record.get("fields", {})}


def run(payload):
    as_of = date.fromisoformat(payload["as_of"])
    batch, included, excluded = [], {}, set()
    for record in payload["records"]:
        verdict = review_record(record, as_of)
        ident = (verdict["institution_id"], verdict["person_id"])
        if ident in excluded:
            raise ValueError("repeated candidate at the same institution")
        excluded.add(ident)
        batch.append(verdict)
        if verdict["outcome"] not in {"accepted", "review"}:
            continue
        key = verdict["person_id"]
        if key in included:
            prev = included[key]
            if (prev["name"], prev["position"], prev["group"]) != (verdict["name"], verdict["position"], verdict["group"]):
                raise ValueError("same stable identity has inconsistent admitted roles")
            prev["institution_ids"].append(verdict["institution_id"])
            for value in ("reasons", "urls"):
                prev[value] = list(dict.fromkeys(prev[value] + verdict[value]))
            if verdict["fill"] == "red" or (verdict["fill"] == "yellow" and prev["fill"] == "accepted"):
                prev["fill"], prev["outcome"] = verdict["fill"], verdict["outcome"]
        else:
            included[key] = dict(verdict, institution_ids=[verdict["institution_id"]])
    main = list(included.values())
    review = [row for row in main if row["fill"] in {"yellow", "red"}]
    return {"as_of": str(as_of), "audit": batch, "main": main, "manual_review": review,
            "counts": dict(Counter(r["outcome"] for r in batch))}


def output_row(record):
    urls = record["urls"]
    core = {"类别": record["group"], "姓名": record["name"], "工作单位": record["unit"],
            "职位/职务": record["position"], "资料来源": urls[0] if urls else "",
            "补充资料": "\n".join(urls[1:]), "是否双开": record["case"], "是否退休": record["retirement"],
            "身份证号": "", "备注": "；".join(record["reasons"] + ([record["case_stage"]] if record["case_stage"] else []))}
    core.update({key: str(record["fields"].get(value) or "") for key, value in FIELDS.items()})
    return [core[h] for h in HEADERS]


def export_xlsx(result, path):
    try:
        from openpyxl import Workbook, load_workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        raise ValueError("XLSX export requires openpyxl") from exc
    w = Workbook()
    w.active.title = "增量校友名单"
    w.create_sheet("待人工核验")
    for title, key in [("增量校友名单", "main"), ("待人工核验", "manual_review")]:
        tab = w[title]
        headers = HEADERS + (["待核原因"] if key == "manual_review" else [])
        tab.append(headers)
        for cell in tab[1]:
            cell.fill = PatternFill("solid", fgColor="233B50")
            cell.font = Font(bold=True, color="FFFFFF")
        for record in result[key]:
            if not position_title(record["position"]):
                raise ValueError("each exported row requires a specific qualifying position")
            values = output_row(record)
            tab.append(values + (["；".join(record["reasons"])] if key == "manual_review" else []))
            for c in tab[tab.max_row]:
                c.fill = PatternFill("solid", fgColor=COLORS[record["fill"]])
                c.alignment = Alignment(vertical="center", wrap_text=True)
                if c.data_type == "f":
                    c.data_type = "s"
            if values[12]:
                tab.cell(tab.max_row, 13).hyperlink = values[12]
        for col in tab.iter_cols(min_row=1, max_row=1):
            c = col[0]
            tab.column_dimensions[c.column_letter].width = 31 if c.value in {"工作单位", "职位/职务", "资料来源", "补充资料", "备注", "待核原因"} else 15
        tab.freeze_panes = "D2"
        tab.auto_filter.ref = tab.dimensions
    w.save(path)
    saved = load_workbook(path)
    palettes = set(COLORS.values()) - {COLORS["accepted"]}
    pairs = []
    for title in saved.sheetnames:
        sheet = saved[title]
        mapping = {}
        for row, expected in zip(sheet.iter_rows(min_row=2), result["main" if title == "增量校友名单" else "manual_review"], strict=True):
            if not row[7].value or row[2].value != expected["name"] or row[7].value != expected["position"]:
                raise ValueError("exported identity or position differs from the reviewed record")
            color = row[2].fill.fgColor.rgb[-6:]
            if color in palettes:
                mapping[expected["person_id"]] = color
        pairs.append(mapping)
    if pairs[0] != pairs[1]:
        raise ValueError("highlighted identities and colours differ between worksheets")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--xlsx", type=Path)
    args = cli.parse_args()
    try:
        if {args.output.resolve(), args.xlsx.resolve() if args.xlsx else None} & {args.input.resolve()}:
            raise ValueError("outputs must be separate from the evidence input")
        result = run(json.loads(args.input.read_text(encoding="utf-8")))
        if args.xlsx:
            export_xlsx(result, args.xlsx)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (TypeError, KeyError, ValueError, OSError) as e:
        cli.exit(2, f"{e}\n")


if __name__ == "__main__":
    main()
