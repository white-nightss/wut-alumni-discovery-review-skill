# 武理校友挖掘与复核

独立的 Codex Agent Skill。可以从目标机构发现武汉理工大学及前身校友，按现任职务和国家级头衔筛选，也可以只复核已有名单、重跑准入逻辑或导出 Excel。

## 在 Codex 安装

在 Codex 中运行：

```text
$skill-installer 安装 https://github.com/white-nightss/wut-alumni-discovery-review-skill/tree/master/skills/wut-alumni-discovery-review
```

也可以下载 [wut-alumni-discovery-review.zip](https://github.com/white-nightss/wut-alumni-discovery-review-skill/raw/refs/heads/master/wut-alumni-discovery-review.zip)，解压后把其中的 `wut-alumni-discovery-review` 目录复制到 Codex skills 目录。

也可以克隆仓库后，将整个 `skills/wut-alumni-discovery-review` 目录复制到 Codex skills 目录（通常为 `~/.codex/skills`）。安装后开始新对话，直接调用 `$wut-alumni-discovery-review`。

## 使用方式

| 任务 | 提示示例 |
|---|---|
| 端到端 | 「用这个技能从我的机构表挖掘武理校友，核准现任职级和国家级称号，并导出增量名单和待核表。」 |
| 仅发现 | 「从这些机构和指定下属单位发现候选，输出网页来源和待补证据。」 |
| 仅复核 | 「复核这份已有候选名单，只保留通过政商学门槛且能写明职务的人，其他疑点放人工复核。」 |
| 复算或导出 | 「用已归人且有引文的 JSON 重跑准入和标色，导出 Excel。」 |

机构发现与正文取证使用 Agent 可用的网页工具。规则脚本使用 Python 3.10+；需要读取或导出 XLSX 时，在所用 Python 环境中安装 `openpyxl`。仓库不包含账户、私有底册、已有业务名单或任何真实样本。需要增量去重时，用户可以在本地提供既有名录。项目没有调用外部付费接口的默认配置，也没有数据库写入路径。

```bash
python3 skills/wut-alumni-discovery-review/scripts/plan.py institutions.json
python3 skills/wut-alumni-discovery-review/scripts/review.py facts.json --output result.json --xlsx result.xlsx
python3 -m unittest discover -s tests
```

只有职务已确认达标且另有实质疑点的人员进入人工复核。主表和人工复核表都填写具体的达标职位或国家级头衔，两表的红、黄标逐一同色匹配。职级不够、达标岗位已离任或现任无法证实等记录仅进入本地审计。详见 [技能入口](skills/wut-alumni-discovery-review/SKILL.md) 和 [事实输入格式](skills/wut-alumni-discovery-review/references/record-format.md)。
