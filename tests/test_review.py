import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/wut-alumni-discovery-review/scripts"))

from plan import build_plan
from review import export_xlsx, run


def facts(**updates):
    record = {
        "person_id": "p1", "name": "示例甲", "institution_id": "org", "unit": "甲公司",
        "group": "商界", "scope": "confirmed", "identity": {"status": "confirmed", "evidence": ["e1"]},
        "affiliation": {"status": "confirmed", "evidence": ["e2"]},
        "role": {"title": "董事长", "status": "current", "corporate_scope": "company",
                 "evidence": ["e1"], "scope_evidence": ["e1"]},
        "evidence": [
            {"id": "e1", "kind": "official", "url": "https://example.invalid/office", "quote": "本人现任。"},
            {"id": "e2", "kind": "official", "url": "https://example.invalid/school", "quote": "本人已毕业。"},
            {"id": "e3", "kind": "search_snippet", "url": "https://example.invalid/snippet", "quote": "摘要。"},
        ],
    }
    return record | updates


def evaluate(*records):
    return run({"as_of": "2026-12-08", "records": records})


class WorkflowTest(unittest.TestCase):
    def test_lookup_queries_only_have_institution_and_school(self):
        plan = build_plan([{"unit": "某机构", "group": "政界", "province": "湖北省", "id": "t1"}], 2026)
        self.assertEqual(len(plan[0]["queries"]), 2)
        self.assertIn("湖北省", plan[0]["queries"][0])
        self.assertIn("武汉水运工程学院", plan[0]["queries"][1])

    def test_qualifying_role_then_secondary_review(self):
        r = evaluate(facts(issues=[{"kind": "education", "basis": "毕业年份冲突"}]))
        self.assertEqual(r["main"], r["manual_review"])
        self.assertEqual(r["main"][0]["fill"], "yellow")
        self.assertEqual(r["main"][0]["position"], "董事长")

    def test_main_role_gate_excludes_unverified_historical_and_branch(self):
        for attrs in ({"status": "historical"}, {"status": "unknown"}, {"corporate_scope": "branch"},
                      {"title": "普通董事", "senior_management": False},
                      {"title": "独立非执行董事"}, {"title": ""}, {"evidence": ["e3"]},
                      {"title": "执行董事", "operating_management": False}):
            with self.subTest(attrs=attrs):
                base = facts()
                base["role"].update(attrs)
                base["issues"] = [{"kind": "education", "basis": "疑点"}]
                r = evaluate(base)
                self.assertFalse(r["main"])
                self.assertFalse(r["manual_review"])

    def test_chief_technology_officer_needs_company_level_management_evidence(self):
        for title in ("首席技术官", "首席技术官（CTO）", "CTO"):
            with self.subTest(title=title):
                row = facts()
                row["role"].update(title=title)
                self.assertFalse(evaluate(row)["main"])
                row["role"]["senior_management"] = True
                self.assertEqual(evaluate(row)["main"][0]["position"], title)
                row["role"]["corporate_scope"] = "department"
                self.assertFalse(evaluate(row)["main"])

    def test_hubei_extra_requirement_and_outside_floor(self):
        for title, province, level, principal, admitted in [
            ("副县长", "湖北省", "county_deputy", True, True),
            ("市直部门副主任", "湖北省", "county_head", False, False),
            ("镇长", "湖北省", "township_head", True, False),
            ("县长", "湖南省", "county_head", True, False),
            ("省交通运输厅副厅长", "河南省", "bureau_deputy", False, True),
        ]:
            issue = {"kind": "birth", "basis": "公开履历的出生年月互相矛盾"}
            q = facts(group="政界", issues=[issue], role={"title": title, "status": "current", "level": level,
                "province": province, "leadership": True, "local_principal": principal,
                "evidence": ["e1"], "level_evidence": ["e1"]})
            result = evaluate(q)
            self.assertEqual(bool(result["main"]), admitted)
            self.assertEqual(result["main"], result["manual_review"])

    def test_conflict_about_the_qualifying_appointment_keeps_both_sheets_empty(self):
        issue = {"kind": "education", "basis": "有毕业年份疑点"}
        for job_review in ("material_conflict", "ended_without_successor"):
            with self.subTest(job_review=job_review):
                result = evaluate(facts(retirement={"job_review": job_review}, issues=[issue]))
                self.assertEqual(result["audit"][0]["outcome"], "unverified_role")
                self.assertEqual(result["main"], [])
                self.assertEqual(result["manual_review"], [])

    def test_confirmed_terms_apply_to_the_review_date(self):
        for start, end, term_evidence, expected in [
            ("2025-10-24", "2026-10-23", ["e1"], "excluded_role"),
            ("2026-12-09", None, ["e1"], "excluded_role"),
            ("2025-10-24", "2026-12-08", ["e1"], "review"),
            (None, "2026-12-08", ["e3"], "unverified_role"),
        ]:
            with self.subTest(start=start, end=end, term_evidence=term_evidence):
                row = facts(issues=[{"kind": "education", "basis": "毕业年份冲突"}])
                row["role"].update(term_start=start, term_end=end, term_evidence=term_evidence)
                result = evaluate(row)
                self.assertEqual(result["audit"][0]["outcome"], expected)
                self.assertEqual(result["main"], result["manual_review"])
                self.assertEqual(bool(result["main"]), expected == "review")

        row = facts()
        row["role"].update(term_start="2026-12-01", term_end="2026-11-30", term_evidence=["e1"])
        with self.assertRaisesRegex(ValueError, "term_end precedes term_start"):
            evaluate(row)

    def test_government_requires_a_specific_position(self):
        for title in ("", "—", "待核", "领导职务"):
            with self.subTest(title=title):
                result = evaluate(facts(group="政界", role={"title": title, "status": "current",
                    "level": "bureau_deputy", "province": "河南省", "leadership": True,
                    "evidence": ["e1"], "level_evidence": ["e1"]}))
                self.assertEqual(result["audit"][0]["outcome"], "unverified_role")
                self.assertEqual(result["main"], [])
                self.assertEqual(result["manual_review"], [])

    def test_academic_title_is_first_and_gates_admission(self):
        role = {"title": "教授", "status": "award", "national_award": "全国优秀教师",
                "award_status": "verified", "evidence": ["e1"], "award_evidence": ["e1"]}
        self.assertEqual(evaluate(facts(group="学界",role=role))["main"][0]["position"], "全国优秀教师、教授")
        failed = evaluate(facts(group="学界", role=role | {"award_status": "unmet"},
                                issues=[{"kind": "education", "basis": "毕业年份冲突"}]))
        self.assertEqual(failed["main"], [])
        self.assertEqual(failed["manual_review"], [])
        award_only = role | {"title": "待核", "evidence": []}
        self.assertEqual(evaluate(facts(group="学界", role=award_only))["main"][0]["position"], "全国优秀教师")
        valid = evaluate(facts(group="学界", role=role, retirement={"job_review": "material_conflict"}))
        self.assertEqual(valid["main"], valid["manual_review"])
        self.assertEqual(valid["main"][0]["fill"], "yellow")

    def test_death_cannot_coexist_with_a_qualifying_current_appointment(self):
        death = {"death_confirmed": True, "death_date": "2024-05", "death_evidence": ["e1"]}
        business = evaluate(facts(retirement=death))
        self.assertEqual(business["audit"][0]["outcome"], "excluded_role")
        self.assertEqual(business["main"], [])
        self.assertEqual(business["manual_review"], [])
        academic = evaluate(facts(group="学界", role={"status": "award", "award_status": "verified",
                         "national_award": "中国科学院院士", "award_evidence": ["e1"]}, retirement=death))
        self.assertEqual(academic["main"], academic["manual_review"])
        self.assertEqual(academic["main"][0]["fill"], "red")

    def test_existing_reference_cannot_bypass_role_gate(self):
        record = facts(duplicate={"status": "confirmed", "reference_id": "older-1", "evidence": ["e2"]})
        self.assertEqual(evaluate(record)["audit"][0]["outcome"], "already_listed")
        record["role"]["status"] = "historical"
        self.assertEqual(evaluate(record)["audit"][0]["outcome"], "excluded_role")

    def test_red_wins_and_exports(self):
        r = evaluate(facts(retirement={"case_confirmed": True, "case_stage": "接受审查调查", "case_evidence": ["e1"]},
                           issues=[{"kind": "education", "basis": "毕业年份冲突"}]))
        self.assertEqual(r["main"][0]["fill"], "red")
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl is unavailable")
        with tempfile.TemporaryDirectory() as path:
            export_xlsx(r, Path(path) / "checked.xlsx")


if __name__ == "__main__":
    unittest.main()
