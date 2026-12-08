#!/usr/bin/env python3
"""Check evidence-backed retirement and workbook decisions without touching external systems."""

import argparse
from calendar import monthrange
from datetime import date
import json
import re
import sys
from urllib.parse import urlsplit

from position_order import highest_positions

COLORS = {"red": "#FBDCDD", "yellow": "#FFF1BF", "blue": "#F1F6FA"}
GRADUATE_AGE = {"专科": 20, "本科": 21, "硕士": 23, "博士": 26}
EQUIVALENT = {"大专": "专科", "大普": "专科", "学士": "本科"}
LATER_WORK = {"none_found", "current_found", "not_checked"}
ELIGIBILITY = {"confirmed", "pending", "excluded"}
ROLE_GATE = {"verified", "unverified", "unmet"}
JOB_REVIEW = {"none", "ended_without_successor", "material_conflict"}
PARTIAL_DATE = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


def latest_possible(value):
    """Convert a partial ISO date to its latest possible date."""
    if not value or value in {"0000", "0000-00-00"}:
        return None
    if not isinstance(value, str) or not (m := PARTIAL_DATE.fullmatch(value)):
        raise ValueError("expected YYYY, YYYY-MM or YYYY-MM-DD")
    year, month, day = (int(part or 0) for part in m.groups())
    if not year or (day and not month):
        raise ValueError("invalid partial date")
    month = month or 12
    return date(year, month, day or monthrange(year, month)[1])


def completed_years(earlier, as_of):
    return as_of.year - earlier.year - ((as_of.month, as_of.day) < (earlier.month, earlier.day))


def age_floor(record, as_of):
    born = latest_possible(record.get("birthday")) if record.get("birthday_verified") else None
    if born is not None:
        if born > as_of:
            raise ValueError("verified birth date is after the review date")
        return completed_years(born, as_of)
    if not record.get("graduation_verified"):
        return None
    year = record.get("graduation_year")
    credential = record.get("graduation_level", "")
    if isinstance(year, bool) or not isinstance(year, (int, str)) or not re.fullmatch(r"\d{4}", str(year)):
        return None
    if not isinstance(credential, str) or re.search(r"博士后|在读|攻读|未毕业|预计", credential):
        return None
    levels = {EQUIVALENT.get(part, part) for part in re.findall(r"大专|大普|专科|本科|学士|硕士|博士", credential)}
    if len(levels) != 1:
        return None
    finished = date(int(year), 12, 31)
    if finished > as_of:
        return None
    return GRADUATE_AGE[levels.pop()] + completed_years(finished, as_of)


def cutoff(as_of):
    year = as_of.year - 3
    return date(year, as_of.month, min(as_of.day, monthrange(year, as_of.month)[1]))


def verified(record, flag, source):
    if flag in record and not isinstance(record[flag], bool):
        raise ValueError(f"{flag} must be true or false")
    if not record.get(flag):
        return False
    raw = record.get(source)
    if not isinstance(raw, str):
        raise ValueError(f"{source} is required for {flag}")
    parsed = urlsplit(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
        raise ValueError(f"{source} must be a public URL")
    return True


def decide(record, as_of):
    """Apply decisions to reviewer-confirmed evidence, not raw search results."""
    eligibility = record.get("eligibility", "confirmed")
    role_gate = record.get("role_gate", "unverified")
    job_review = record.get("job_review", "none")
    later_work = record.get("later_work", "not_checked")
    if eligibility not in ELIGIBILITY or job_review not in JOB_REVIEW or later_work not in LATER_WORK:
        raise ValueError("unrecognized eligibility, job_review or later_work value")
    if role_gate not in ROLE_GATE:
        raise ValueError("unrecognized role_gate value")
    raw_positions = record.get("positions", [])
    if (not isinstance(raw_positions, list) or
            any(not isinstance(value, str) for value in raw_positions)):
        raise ValueError("positions must be a list of verified role strings")
    position_display = highest_positions(None, unit=record.get("work_unit"), additional=raw_positions)
    admitted = eligibility != "excluded" and role_gate == "verified"
    if admitted and not position_display:
        raise ValueError("a verified role gate requires a nonempty position")
    for flag in ("birthday_verified", "graduation_verified", "retirement_uncertain", "material_other_issue"):
        if flag in record and not isinstance(record[flag], bool):
            raise ValueError(f"{flag} must be true or false")

    death = verified(record, "death_confirmed", "death_source")
    if death and record.get("death_date"):
        when = latest_possible(record["death_date"])
        if when:
            match = PARTIAL_DATE.fullmatch(record["death_date"])
            first_day = date(int(match[1]), int(match[2] or 1) or 1, int(match[3] or 1) or 1)
            if first_day > as_of:
                raise ValueError("death date is after the review date")
    case = verified(record, "case_confirmed", "case_source")
    if case and (not isinstance(record.get("case_stage"), str) or not record["case_stage"].strip()):
        raise ValueError("case_stage is required for a confirmed case flag")
    explicit = verified(record, "retirement_confirmed", "retirement_source")
    end_verified = verified(record, "last_job_end_verified", "last_job_source")
    last_end = latest_possible(record.get("last_job_end")) if end_verified else None
    if end_verified and last_end is None:
        raise ValueError("verified end requires a known last_job_end")
    age = age_floor(record, as_of)

    retired = None
    if explicit:
        retired = "confirmed_with_later_role" if later_work == "current_found" else "confirmed"
    elif (not death and age is not None and age >= 60 and last_end
          and last_end <= cutoff(as_of) and later_work == "none_found"):
        retired = "inferred"

    reasons = []
    if admitted:
        if eligibility == "pending":
            reasons.append("资格待核")
        if job_review == "material_conflict":
            reasons.append("任职资料冲突")
        if job_review == "ended_without_successor" and not retired and not death and later_work != "current_found":
            reasons.append("末任已结束，现职待核")
        if record.get("retirement_uncertain") and not retired and not death:
            reasons.append("退休状态待核")
        if record.get("material_other_issue"):
            reasons.append("有其他实质疑点")
        if case:
            reasons.append("案件状态")
        if death:
            reasons.append("逝世信息")
    fill = None
    if admitted:
        fill = COLORS["red"] if case or death else COLORS["yellow"] if reasons else COLORS["blue"]
    return {
        "key": record.get("key"),
        "position_display": position_display,
        "role_gate": role_gate,
        "age_min": age,
        "three_year_cutoff": cutoff(as_of).isoformat(),
        "last_end_upper": last_end.isoformat() if last_end else None,
        "retirement": "是" if retired else "否",
        "retirement_basis": retired,
        "case_flag": "是" if case else "否",
        "case_stage": record["case_stage"] if case else None,
        "deceased": death,
        "include_main": admitted,
        "include_manual": bool(reasons),
        "review_reasons": reasons,
        "fill": fill,
    }


def self_test():
    day = date(2026, 12, 8)
    link = "https://example.invalid/notice"
    eligible_role = {"role_gate": "verified", "positions": ["国家级教学名师"]}
    boundary = {
        **eligible_role,
        "birthday": "1965-00-00", "birthday_verified": True,
        "last_job_end": "2023-12-08", "last_job_end_verified": True, "last_job_source": link,
        "later_work": "none_found", "job_review": "ended_without_successor",
    }
    exact = decide(boundary, day)
    assert exact["retirement_basis"] == "inferred"
    assert exact["fill"] == COLORS["blue"] and not exact["include_manual"]
    cutoff_ambiguous = decide({**boundary, "last_job_end": "2023-12", "retirement_uncertain": True}, day)
    assert cutoff_ambiguous["retirement"] == "否" and cutoff_ambiguous["include_manual"]
    assert cutoff_ambiguous["last_end_upper"] == "2023-12-31"
    assert decide({**boundary, "last_job_end": "2023-12-09"}, day)["retirement"] == "否"
    assert decide({**boundary, "later_work": "current_found"}, day)["retirement"] == "否"
    assert decide({**boundary, "later_work": "not_checked"}, day)["retirement"] == "否"
    assert decide({**boundary, "birthday": "1966-12-09"}, day)["retirement"] == "否"
    graduate = {
        **boundary, "birthday_verified": False, "graduation_verified": True,
        "graduation_year": 1985, "graduation_level": "本科（学士）",
    }
    assert decide(graduate, day)["retirement_basis"] == "inferred"
    assert decide({**graduate, "graduation_level": "攻读博士"}, day)["age_min"] is None
    rehired = decide({
        **eligible_role,
        "retirement_confirmed": True, "retirement_source": link, "later_work": "current_found",
    }, day)
    assert rehired["retirement_basis"] == "confirmed_with_later_role" and not rehired["include_manual"]
    dead = decide({
        **boundary, "death_confirmed": True, "death_source": link, "death_date": "2025-12-22",
        "retirement_confirmed": True, "retirement_source": link,
    }, day)
    assert dead["fill"] == COLORS["red"] and dead["retirement"] == "是" and dead["case_flag"] == "否"
    only_dead = decide({**boundary, "death_confirmed": True, "death_source": link,
                        "retirement_uncertain": True}, day)
    assert only_dead["retirement"] == "否" and only_dead["include_main"] and only_dead["include_manual"]
    investigation = decide({**eligible_role, "case_confirmed": True, "case_source": link, "case_stage": "接受审查调查"}, day)
    assert investigation["fill"] == COLORS["red"] and investigation["case_stage"] == "接受审查调查"
    unresolved = decide({**eligible_role, "eligibility": "pending", "death_confirmed": True, "death_source": link}, day)
    assert unresolved["fill"] == COLORS["red"] and unresolved["include_manual"] and unresolved["include_main"]
    uncertain = decide({**eligible_role, "eligibility": "pending"}, day)
    assert uncertain["fill"] == COLORS["yellow"] and uncertain["include_main"] and uncertain["include_manual"]
    excluded = decide({**eligible_role, "eligibility": "excluded", "death_confirmed": True, "death_source": link}, day)
    assert excluded["fill"] is None and not excluded["include_manual"] and not excluded["include_main"]
    ordinary = decide({
        "role_gate": "verified",
        "db_link_status": "ambiguous_same_name",
        "work_unit": "某大学某学院",
        "positions": ["博士生导师", "教授", "院党委书记", "二级教授", "学院关工委主任"],
    }, day)
    assert ordinary["fill"] == COLORS["blue"] and not ordinary["include_manual"]
    assert ordinary["position_display"] == "院党委书记、二级教授、博士生导师"
    for role_gate in ("unverified", "unmet"):
        rejected = decide({**eligible_role, "role_gate": role_gate, "material_other_issue": True}, day)
        assert not rejected["include_main"] and not rejected["include_manual"] and rejected["fill"] is None
    try:
        decide({"role_gate": "verified", "positions": ["  "]}, day)
    except ValueError:
        pass
    else:
        raise AssertionError("a verified role gate accepted an empty position")
    assert decide({
        "positions": ["党组成员", "副局长（挂职）", "四级调研员", "工会副主席"],
    }, day)["position_display"] == "副局长（挂职）、党组成员、四级调研员"
    try:
        decide({"death_confirmed": True}, day)
    except ValueError:
        pass
    else:
        raise AssertionError("death without evidence was accepted")
    print("Self-test passed: age, three-year boundary, current role, queue, colors and position order.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("input", nargs="?", help="local JSON file, or - for stdin")
    opt = parser.parse_args()
    if opt.self_test:
        self_test()
        return
    if opt.input is None:
        parser.error("use --self-test or pass an input file")
    try:
        if opt.input == "-":
            data = json.load(sys.stdin)
        else:
            with open(opt.input, encoding="utf-8") as source:
                data = json.load(source)
        as_of = date.fromisoformat(data["as_of"])
        results = []
        keys = set()
        for number, record in enumerate(data["records"], 1):
            try:
                key = record.get("key")
                if not isinstance(key, str) or not key.strip() or key in keys:
                    raise ValueError("requires a unique nonempty key")
                if record.get("eligibility") not in ELIGIBILITY:
                    raise ValueError("eligibility must be explicitly reviewed")
                if record.get("role_gate") not in ROLE_GATE:
                    raise ValueError("role_gate must be explicitly reviewed")
                keys.add(key)
                results.append(decide(record, as_of))
            except (ValueError, AttributeError, TypeError) as error:
                raise ValueError(f"record {number}: {error}") from error
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, str(error) + "\n")
    json.dump({"as_of": as_of.isoformat(), "results": results}, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
