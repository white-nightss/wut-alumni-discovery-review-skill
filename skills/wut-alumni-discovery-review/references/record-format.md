# 复核输入契约

UTF-8 JSON。全流程先为机构生成查询计划，留存公开检索、取证和实际候选，逐人的证据事实填入该契约。只复核已有名单时，同样先做归人和核实，再送入规则。已有达标结果可保留证据后重跑某一阶段。

每个 `records` 项用 `institution_id` 表示输入机构，用稳定 `person_id` 表示已归同一人。仅同名时分别建键，已核同人跨机构重复观察可以用同一键。机构归属的 `scope` 为 `confirmed`、`outside` 或 `unverified`；只有前者继续进入资格判定。身份 `identity.status` 必须是经公开正文归人的 `confirmed`。

| 字段 | 支持值和取证要求 |
|---|---|
| `affiliation.status` | `confirmed` 正式校友或本地证据已核，`credible_incomplete` 同人已核、有可信入学或校友关系线索而学籍细节待核，`absent`、`conflict` 或 `unverified`。附引用。 |
| `role.status` | 实际任职时态 `current`、`historical`、`unknown` 或学术荣誉 `award`。政商界必须有可证现任，学界另查头衔。 |
| `role.term_start`、`role.term_end` | 政商界可选，填写已证实的实际生效日或最后有效日，格式 `YYYY-MM-DD`。有日期时用 `role.term_evidence` 引用生效、期限或续任的可读原文。拟任公告发布日期不能当作生效日，日期不能可靠确定时用 `role.status` 表达现任是否可证。复核日在已证实的期限外时剔除。 |
| `role.title` | 政商界填写已取证的具体达标任职。学界填写另有正文支持的职务，普通职务未证时可省略，由已核国家级头衔填入职位列。 |
| 政界岗位 | `province`、`leadership`、`level`、`level_evidence`。职级由低到高包括 `township_deputy`、`township_head`、`county_deputy`、`county_head`、`bureau_deputy`、`bureau_head`、`provincial_deputy`、`provincial_head`、`national_deputy`、`national_head`。湖北县处正副职还须填 `local_principal` 并有支持辖区和实职性质的证据。 |
| 商界岗位 | `corporate_scope` 取 `company`、`branch`、`department`、`project`、`ordinary_board`、`shareholder` 或 `advisor`。核实公司范围后用 `scope_evidence`。执行董事的实际经营责任用 `operating_management`，特殊职位的正式高管任命用 `senior_management`。 |
| 学界岗位 | `national_award` 确切头衔、`award_status` 与 `award_evidence`。本人已获授或已入选填 `verified`，已证实仅有常规或地方头衔填 `unmet`，其余状态留不确定。 |
| `evidence[*]` | 严格独立的短引文、ID、类别。类型为 `official`、`publisher`、`attributed_body`、`verified_local`、`search_snippet`。本地证据不得写真实 URL 或路径，可用私有行号和摘要。摘要不能证明准入。 |
| `issues[*]` | 只填达标后的实质待核，类型 `education`、`birth`、`location`、`retirement`、`other`，附 `basis`，可加证据 ID。职级、管理范围、获授或现任不确定时在 `role` 记录，不能用 `other` 下发人工复核。缺 DB ID、空白日期和同名自身不用提交。 |
| `duplicate` | 可省略。只有独立既有基线中确证同人时填 `{"status":"confirmed","reference_id":"既有记录键","evidence":["e1"]}`。不使用验收名单。 |
| `retirement` | 可省略。采用技能附带的三年退任规则，支持 `birthday`、`birthday_verified`、`graduation_year`、`graduation_level`、`graduation_verified`、`later_work`、`last_job_end`、`last_job_end_verified`、`retirement_confirmed`、`retirement_uncertain`、`case_confirmed`、`case_stage`、`death_confirmed`、`death_date`。已确认事实分别附 `last_job_evidence`、`retirement_evidence`、`case_evidence`、`death_evidence`。旧输入的 `job_review` 为 `material_conflict` 或 `ended_without_successor` 时，政商界的达标现任视为未证，不能入表。 |

以下为合成样例，引用内容纯属示例。执行：`python3 scripts/review.py facts.json --output result.json --xlsx result.xlsx`。

```json
{
  "as_of": "2026-12-08",
  "records": [
    {
      "person_id": "synthetic-01",
      "name": "示例甲",
      "institution_id": "org-001",
      "unit": "甲示例公司",
      "group": "商界",
      "scope": "confirmed",
      "identity": {"status": "confirmed", "evidence": ["e1"]},
      "affiliation": {"status": "confirmed", "evidence": ["e2"]},
      "role": {
        "title": "公司总经理",
        "status": "current",
        "corporate_scope": "company",
        "evidence": ["e1"],
        "scope_evidence": ["e1"]
      },
      "issues": [{"kind": "education", "basis": "同人两条毕业年份材料不一致"}],
      "evidence": [
        {"id": "e1", "kind": "official", "url": "https://example.invalid/appointment", "quote": "示例甲担任本公司总经理。"},
        {"id": "e2", "kind": "official", "url": "https://example.invalid/alumni", "quote": "示例甲为武汉理工大学校友。"}
      ],
      "fields": {"location": "湖北省武汉市"}
    }
  ]
}
```
