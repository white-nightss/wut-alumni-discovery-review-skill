#!/usr/bin/env python3
"""Form institution-only discovery queries for a public research tool."""

import argparse
import csv
import json
from pathlib import Path
import sys

SCHOOLS = (
    "武汉理工大学", "武汉工业大学", "武汉交通科技大学", "武汉水运工程学院",
    "武汉汽车工业大学", "武汉工学院", "武汉建筑材料工业学院",
)
TRACKS = {
    "政界": ("领导班子 领导简历 任免", "毕业 现任 简历"),
    "商界": ("董事长 总经理 高级管理人员 官网 公告", "董事长 总经理 董事 高管"),
    "学界": ("两院院士 国家级人才 国务院特殊津贴 教授 学术 人才", "(院士 OR 长江学者 OR 杰青 OR 优青 OR 国务院政府特殊津贴) 教授"),
    "未指定": ("机构官网 领导班子 师资 高级管理人员", "现任 职务 毕业 校友"),
}
SHEET_TRACKS = {"A": "政界", "B": "商界", "C": "学界"}


def clean(value):
    return " ".join(str(value or "").split())


def tabular(records, sheet=None):
    for number, row in records:
        unit = row.get("机构名称") or row.get("工作单位") or row.get("unit")
        if not clean(unit):
            continue
        yield {
            "id": clean(row.get("id")) or (f"{sheet}:{number}" if sheet else str(number)),
            "unit": clean(unit),
            "group": clean(row.get("group") or row.get("类别")) or SHEET_TRACKS.get((sheet or "")[:1], "未指定"),
            "province": clean(row.get("province") or row.get("省级行政区") or row.get("总部所在省份")),
        }


def load_input(path, selected):
    if path.suffix.lower() == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError("XLSX input requires openpyxl") from exc
        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            sheets = [s for s in workbook if not selected or s.title == selected]
            if not sheets:
                raise ValueError("worksheet does not exist")
            for sheet in sheets:
                rows = sheet.iter_rows(values_only=True)
                labels = next(rows, ())
                if not ({"机构名称", "工作单位", "unit"} & set(labels)):
                    continue
                yield from tabular(
                    ((n, dict(zip(labels, r))) for n, r in enumerate(rows, 2)),
                    sheet.title,
                )
        finally:
            workbook.close()
        return
    with path.open(encoding="utf-8-sig", newline="") as handle:
        if path.suffix.lower() == ".csv":
            yield from tabular(enumerate(csv.DictReader(handle), 2))
        else:
            data = json.load(handle)
            source = data["institutions"] if isinstance(data, dict) else data
            yield from tabular(enumerate(source, 1))


def build_plan(entries, year=None):
    schools = "(" + " OR ".join(f'"{s}"' for s in SCHOOLS) + ")"
    seen = set()
    plan = []
    for entry in entries:
        key = (entry["unit"], entry["province"])
        if key in seen:
            continue
        seen.add(key)
        group = entry["group"]
        official, cross = TRACKS.get(group, TRACKS["未指定"])
        unit = entry["unit"].replace('"', "")
        place = entry["province"]
        anchor = f'"{unit}"'
        if place and place not in unit:
            anchor += f" {place}"
        first = f"{anchor} {official}" + (f" {year}" if year and group != "学界" else "")
        plan.append({**entry, "queries": [first, f"{anchor} {schools} {cross}"]})
    if not plan:
        raise ValueError("no institution names found")
    return plan


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--sheet")
    p.add_argument("--year", type=int)
    opt = p.parse_args()
    try:
        data = build_plan(load_input(opt.input, opt.sheet), opt.year)
    except (OSError, ValueError, TypeError, KeyError) as e:
        p.exit(2, f"{e}\n")
    json.dump({"institutions": data}, sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
