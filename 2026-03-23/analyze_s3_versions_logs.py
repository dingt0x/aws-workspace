#!/usr/bin/env python3
import boto3, json
from botocore.exceptions import ClientError
from datetime import datetime, timedelta

PROFILES = [
    ("odp-odp-nprod",   "193198849623"),
    ("odp-odp-prod",    "193909384525"),
    ("odp-dms-stg",     "717872873773"),
    ("odp-dst-asc-cn",  "976481174057"),
    ("odp-dst-dev-cn",  "441968874160"),
    ("odp-dst-prd-cn",  "450214542126"),
    ("odp-dst-stg-cn",  "442019861593"),
    ("odp-dst-rsvp-cn", "193115319963"),
    ("odp-inspect-cn",  "194112078216"),
    ("odp-sde-cn",      "194105738000"),
]

REGIONS = ["cn-north-1", "cn-northwest-1"]
S3_PRICE_STANDARD = 0.1749  # CNY/GB/月

# 日志桶关键词
LOG_KEYWORDS = ["log", "cloudtrail", "elk", "siem", "cirt"]

versioned_buckets = []
log_buckets = []

for profile, account_id in PROFILES:
    print(f"\n扫描账号: {profile} ({account_id})")
    session = boto3.Session(profile_name=profile)
    
    for region in REGIONS:
        try:
            s3 = session.client("s3", region_name=region)
            cw = session.client("cloudwatch", region_name=region)
            
            buckets_resp = s3.list_buckets()
            buckets = buckets_resp.get("Buckets", [])
            
            for bucket in buckets:
                bucket_name = bucket["Name"]
                
                try:
                    loc = s3.get_bucket_location(Bucket=bucket_name)
                    bucket_region = loc.get("LocationConstraint") or "cn-north-1"
                    
                    if bucket_region != region:
                        continue
                    
                    # 获取标准存储大小
                    size_metric = cw.get_metric_statistics(
                        Namespace="AWS/S3",
                        MetricName="BucketSizeBytes",
                        Dimensions=[
                            {"Name": "BucketName", "Value": bucket_name},
                            {"Name": "StorageType", "Value": "StandardStorage"}
                        ],
                        StartTime=datetime.now() - timedelta(days=2),
                        EndTime=datetime.now(),
                        Period=86400,
                        Statistics=["Average"]
                    )
                    
                    size_bytes = 0
                    if size_metric["Datapoints"]:
                        size_bytes = size_metric["Datapoints"][0]["Average"]
                    
                    size_gb = round(size_bytes / (1024**3), 2)
                    
                    if size_gb < 1:
                        continue
                    
                    # 检查版本控制
                    versioning = s3.get_bucket_versioning(Bucket=bucket_name)
                    is_versioned = versioning.get("Status") == "Enabled"
                    
                    # 检查生命周期
                    has_lifecycle = False
                    has_noncurrent_expiration = False
                    try:
                        lifecycle = s3.get_bucket_lifecycle_configuration(Bucket=bucket_name)
                        has_lifecycle = True
                        # 检查是否有旧版本过期规则
                        for rule in lifecycle.get("Rules", []):
                            if "NoncurrentVersionExpiration" in rule:
                                has_noncurrent_expiration = True
                                break
                    except ClientError:
                        pass
                    
                    monthly_cost = round(size_gb * S3_PRICE_STANDARD, 2)
                    
                    # 分析版本控制桶
                    if is_versioned and not has_noncurrent_expiration and size_gb > 5:
                        # 尝试获取版本存储大小
                        try:
                            # 采样前100个对象检查版本数
                            paginator = s3.get_paginator("list_object_versions")
                            sample_versions = 0
                            sample_objects = 0
                            
                            for page in paginator.paginate(Bucket=bucket_name, MaxKeys=100):
                                versions = page.get("Versions", [])
                                sample_objects = len(set(v["Key"] for v in versions))
                                sample_versions = len(versions)
                                break
                            
                            if sample_objects > 0:
                                avg_versions = sample_versions / sample_objects
                                # 估算旧版本占用空间（假设平均每个对象有avg_versions个版本）
                                if avg_versions > 1.5:
                                    old_version_ratio = (avg_versions - 1) / avg_versions
                                    old_version_size = size_gb * old_version_ratio
                                    old_version_cost = round(old_version_size * S3_PRICE_STANDARD, 2)
                                    
                                    versioned_buckets.append({
                                        "account": profile,
                                        "bucket": bucket_name,
                                        "region": region,
                                        "total_size_gb": size_gb,
                                        "avg_versions": round(avg_versions, 1),
                                        "old_version_size_gb": round(old_version_size, 2),
                                        "old_version_cost": old_version_cost,
                                        "monthly_cost": monthly_cost
                                    })
                                    print(f"  [版本] {bucket_name}: {size_gb}GB, 平均{avg_versions:.1f}个版本, 旧版本~{old_version_size:.1f}GB (¥{old_version_cost}/月)")
                        except Exception as e:
                            pass
                    
                    # 分析日志桶
                    is_log_bucket = any(kw in bucket_name.lower() for kw in LOG_KEYWORDS)
                    if is_log_bucket and size_gb > 5:
                        # 日志桶假设：
                        # - 90天以上的日志可以转Glacier (节省80%)
                        # - 假设50%的日志超过90天
                        archivable_ratio = 0.5
                        archivable_size = size_gb * archivable_ratio
                        glacier_cost = archivable_size * 0.0349  # Glacier价格
                        current_cost = archivable_size * S3_PRICE_STANDARD
                        saving = round(current_cost - glacier_cost, 2)
                        
                        log_buckets.append({
                            "account": profile,
                            "bucket": bucket_name,
                            "region": region,
                            "total_size_gb": size_gb,
                            "archivable_size_gb": round(archivable_size, 2),
                            "current_cost": monthly_cost,
                            "potential_saving": saving
                        })
                        print(f"  [日志] {bucket_name}: {size_gb}GB, 可归档~{archivable_size:.1f}GB (节省¥{saving}/月)")
                
                except Exception as e:
                    pass
        
        except Exception as e:
            pass

# 汇总
print(f"\n\n{'='*70}")
print("3. 版本控制旧版本清理分析")
print(f"{'='*70}")

total_old_version_size = sum(b["old_version_size_gb"] for b in versioned_buckets)
total_old_version_cost = sum(b["old_version_cost"] for b in versioned_buckets)

print(f"启用版本控制但无过期策略的桶: {len(versioned_buckets)} 个")
print(f"估算旧版本占用空间: {total_old_version_size:.2f} GB")
print(f"估算旧版本月费用: ¥{total_old_version_cost:.2f}")
print(f"\n建议: 配置旧版本30天后自动删除，可节省 ¥{total_old_version_cost:.2f}/月")

if versioned_buckets:
    print("\nTop 10 需要清理的版本控制桶:")
    for b in sorted(versioned_buckets, key=lambda x: x["old_version_cost"], reverse=True)[:10]:
        print(f"  {b['account']:20s} {b['bucket']:45s} 旧版本{b['old_version_size_gb']:>8.1f}GB ¥{b['old_version_cost']:>7.2f}/月")

print(f"\n\n{'='*70}")
print("4. 日志桶归档分析")
print(f"{'='*70}")

total_log_size = sum(b["total_size_gb"] for b in log_buckets)
total_archivable = sum(b["archivable_size_gb"] for b in log_buckets)
total_log_saving = sum(b["potential_saving"] for b in log_buckets)

print(f"日志桶数量: {len(log_buckets)} 个")
print(f"日志总大小: {total_log_size:.2f} GB")
print(f"可归档大小 (>90天): {total_archivable:.2f} GB (估算50%)")
print(f"潜在节省 (转Glacier): ¥{total_log_saving:.2f}/月")
print(f"\n建议: 配置90天后转Glacier归档，可节省 ¥{total_log_saving:.2f}/月")

if log_buckets:
    print("\nTop 10 需要归档的日志桶:")
    for b in sorted(log_buckets, key=lambda x: x["potential_saving"], reverse=True)[:10]:
        print(f"  {b['account']:20s} {b['bucket']:45s} {b['total_size_gb']:>8.1f}GB 节省¥{b['potential_saving']:>7.2f}/月")

print(f"\n\n{'='*70}")
print("总结")
print(f"{'='*70}")
print(f"3. 清理旧版本预计节省: ¥{total_old_version_cost:.2f}/月")
print(f"4. 日志归档预计节省: ¥{total_log_saving:.2f}/月")
print(f"合计预计节省: ¥{total_old_version_cost + total_log_saving:.2f}/月")
print(f"年度节省: ¥{(total_old_version_cost + total_log_saving) * 12:.2f}")

# 保存结果
result = {
    "versioned_buckets": versioned_buckets,
    "log_buckets": log_buckets,
    "summary": {
        "old_version_saving": total_old_version_cost,
        "log_archive_saving": total_log_saving,
        "total_monthly_saving": total_old_version_cost + total_log_saving,
        "total_yearly_saving": (total_old_version_cost + total_log_saving) * 12
    }
}

with open("/Users/dingt/s3_version_log_analysis.json", "w") as f:
    json.dump(result, f, indent=2, ensure_ascii=False)

print(f"\n✅ 详细报告已保存: /Users/dingt/s3_version_log_analysis.json")
