# 2026-03-23 工作记录

## 背景

对 AWS 中国区（cn-northwest-1 / cn-north-1）多账号的 S3 和 EBS 资源进行成本分析，涉及以下 10 个账号：

| 账号名 | 账号 ID |
|---|---|
| odp-odp-nprod | 193198849623 |
| odp-odp-prod | 193909384525 |
| odp-dms-stg | 717872873773 |
| odp-dst-asc-cn | 976481174057 |
| odp-dst-dev-cn | 441968874160 |
| odp-dst-prd-cn | 450214542126 |
| odp-dst-stg-cn | 442019861593 |
| odp-dst-rsvp-cn | 193115319963 |
| odp-inspect-cn | 194112078216 |
| odp-sde-cn | 194105738000 |

---

## 脚本说明

### analyze_s3.py
扫描所有账号的 S3 桶，通过 CloudWatch 获取存储大小和对象数量，按标准存储价格（¥0.1749/GB/月）估算月费用，并识别优化机会：
- 无生命周期策略的大桶（>10GB）
- 已启用版本控制但无旧版本过期策略的桶
- 超过 100GB 的大桶

输出结果保存至 `s3_analysis.json`。

### analyze_s3_versions_logs.py
深度分析两类高成本桶：
1. 版本控制桶：采样对象版本数，估算旧版本占用空间和费用
2. 日志桶（含 log/cloudtrail/elk/siem/cirt 关键词）：估算可归档至 Glacier 的数据量和节省

输出结果保存至 `s3_version_log_analysis.json`。

### scan_gp2_ebs.py
扫描所有账号的 gp2 类型 EBS 卷，对比 gp2 vs gp3 的月费用差异，生成 Excel 报告（按账号分色展示），输出至 `ebs_gp2_report.xlsx`。

---

## 分析结果

### S3 成本优化（s3_analysis.json / s3_version_log_analysis.json）

| 优化项 | 预计月节省 | 预计年节省 |
|---|---|---|
| 清理旧版本（配置 NoncurrentVersionExpiration） | ¥1,182.70 | ¥14,192.40 |
| 日志桶归档至 Glacier（90天+） | ¥2,876.32 | ¥34,515.84 |
| 合计 | ¥4,059.02 | ¥48,708.24 |

重点关注：
- `gehc-inspect-cn-elk`（odp-inspect-cn）：31,211 GB 日志，潜在节省 ¥2,184/月
- `odp-cn-prod-ds-pa`（odp-odp-prod）：146,019 GB，无生命周期策略，潜在节省 ¥3,830/月
- `odp-cn-nprod-purpose`（odp-odp-nprod）：旧版本估算 6,364 GB，潜在节省 ¥1,113/月

### EBS gp2 → gp3 迁移（ebs_gp2_report.xlsx）

扫描所有账号 gp2 卷，gp3 相比 gp3 在宁夏区可节省约 20%（¥0.664 → ¥0.5312/GB/月），北京区节省约 20%（¥0.746 → ¥0.5968/GB/月）。详细清单见 Excel 报告。

---

## 数据文件

| 文件 | 说明 |
|---|---|
| s3_analysis.json | S3 全量桶分析结果（大小、费用、优化建议） |
| s3_version_log_analysis.json | 版本控制桶和日志桶深度分析结果 |
| ebs_gp2_report.xlsx | gp2 EBS 卷清单及 gp3 迁移节省估算 |
| odp-odp-nprod-resources.csv / .xlsx | nprod 账号资源清单 |
| odp-all-accounts-resources.xlsx | 全账号资源清单 |
| odp-gp2-ebs-cost2.xlsx | EBS gp2 成本分析（早期版本） |
