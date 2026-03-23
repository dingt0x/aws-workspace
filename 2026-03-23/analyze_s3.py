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

# S3 存储类价格 (CNY/GB/月) - 宁夏区
# 来源: https://www.amazonaws.cn/s3/pricing/
S3_PRICE = {
    "STANDARD": 0.1749,           # 标准存储
    "INTELLIGENT_TIERING": 0.1749, # 智能分层（频繁访问层）
    "STANDARD_IA": 0.0874,        # 标准-IA
    "ONEZONE_IA": 0.0699,         # 单区-IA
    "GLACIER": 0.0349,            # Glacier即时检索
    "DEEP_ARCHIVE": 0.0175,       # Glacier深度归档
}

results = []

for profile, account_id in PROFILES:
    print(f"\n{'='*60}")
    print(f"账号: {profile} ({account_id})")
    print(f"{'='*60}")
    
    session = boto3.Session(profile_name=profile)
    
    for region in REGIONS:
        try:
            s3 = session.client("s3", region_name=region)
            
            # 列出所有桶
            try:
                buckets_resp = s3.list_buckets()
                buckets = buckets_resp.get("Buckets", [])
            except ClientError as e:
                print(f"  [{region}] 无法列出桶: {e}")
                continue
            
            if not buckets:
                continue
            
            print(f"\n[{region}] 找到 {len(buckets)} 个桶")
            
            for bucket in buckets:
                bucket_name = bucket["Name"]
                
                try:
                    # 获取桶位置
                    loc = s3.get_bucket_location(Bucket=bucket_name)
                    bucket_region = loc.get("LocationConstraint") or "cn-north-1"
                    
                    # 只处理当前区域的桶
                    if bucket_region != region:
                        continue
                    
                    # 获取存储指标
                    cw = session.client("cloudwatch", region_name=region)
                    
                    # 获取桶大小（字节）
                    size_metric = cw.get_metric_statistics(
                        Namespace="AWS/S3",
                        MetricName="BucketSizeBytes",
                        Dimensions=[
                            {"Name": "BucketName", "Value": bucket_name},
                            {"Name": "StorageType", "Value": "StandardStorage"}
                        ],
                        StartTime=datetime.utcnow() - timedelta(days=2),
                        EndTime=datetime.utcnow(),
                        Period=86400,
                        Statistics=["Average"]
                    )
                    
                    size_bytes = 0
                    if size_metric["Datapoints"]:
                        size_bytes = size_metric["Datapoints"][0]["Average"]
                    
                    size_gb = round(size_bytes / (1024**3), 2)
                    
                    if size_gb < 0.01:
                        continue
                    
                    # 获取对象数量
                    obj_metric = cw.get_metric_statistics(
                        Namespace="AWS/S3",
                        MetricName="NumberOfObjects",
                        Dimensions=[
                            {"Name": "BucketName", "Value": bucket_name},
                            {"Name": "StorageType", "Value": "AllStorageTypes"}
                        ],
                        StartTime=datetime.utcnow() - timedelta(days=2),
                        EndTime=datetime.utcnow(),
                        Period=86400,
                        Statistics=["Average"]
                    )
                    
                    obj_count = 0
                    if obj_metric["Datapoints"]:
                        obj_count = int(obj_metric["Datapoints"][0]["Average"])
                    
                    # 检查生命周期策略
                    has_lifecycle = False
                    try:
                        s3.get_bucket_lifecycle_configuration(Bucket=bucket_name)
                        has_lifecycle = True
                    except ClientError:
                        pass
                    
                    # 检查版本控制
                    versioning = s3.get_bucket_versioning(Bucket=bucket_name)
                    is_versioned = versioning.get("Status") == "Enabled"
                    
                    # 估算费用（标准存储）
                    monthly_cost = round(size_gb * S3_PRICE["STANDARD"], 2)
                    
                    # 优化建议
                    suggestions = []
                    potential_saving = 0
                    
                    if not has_lifecycle and size_gb > 10:
                        suggestions.append("无生命周期策略")
                        # 假设30%数据可转IA，节省50%
                        potential_saving += round(size_gb * 0.3 * S3_PRICE["STANDARD"] * 0.5, 2)
                    
                    if is_versioned:
                        suggestions.append("已启用版本控制（可能有旧版本占用空间）")
                    
                    if size_gb > 100 and not has_lifecycle:
                        suggestions.append("大桶建议配置智能分层或归档策略")
                    
                    results.append({
                        "account_id": account_id,
                        "account_name": profile,
                        "region": region,
                        "bucket": bucket_name,
                        "size_gb": size_gb,
                        "objects": obj_count,
                        "monthly_cost": monthly_cost,
                        "has_lifecycle": has_lifecycle,
                        "versioned": is_versioned,
                        "suggestions": suggestions,
                        "potential_saving": potential_saving
                    })
                    
                    status = "✓生命周期" if has_lifecycle else "✗无策略"
                    version_flag = "版本控制" if is_versioned else ""
                    
                    print(f"  {bucket_name:40s} {size_gb:>8.2f}GB {obj_count:>8d}对象 ¥{monthly_cost:>7.2f}/月 [{status}] {version_flag}")
                    if suggestions:
                        print(f"    💡 {', '.join(suggestions)} (潜在节省: ¥{potential_saving}/月)")
                
                except ClientError as e:
                    if "NoSuchBucket" not in str(e):
                        print(f"  {bucket_name}: 错误 - {e}")
                except Exception as e:
                    print(f"  {bucket_name}: 异常 - {e}")
        
        except Exception as e:
            print(f"  [{region}] 区域错误: {e}")

# 汇总
print(f"\n\n{'='*60}")
print("汇总分析")
print(f"{'='*60}")

total_size = sum(r["size_gb"] for r in results)
total_cost = sum(r["monthly_cost"] for r in results)
total_saving = sum(r["potential_saving"] for r in results)
no_lifecycle = [r for r in results if not r["has_lifecycle"] and r["size_gb"] > 10]

print(f"总存储: {total_size:.2f} GB")
print(f"总月费用: ¥{total_cost:.2f}")
print(f"潜在节省: ¥{total_saving:.2f} ({total_saving/total_cost*100:.1f}%)" if total_cost > 0 else "")
print(f"\n未配置生命周期的大桶 (>10GB): {len(no_lifecycle)} 个")

if no_lifecycle:
    print("\n优先优化建议:")
    for r in sorted(no_lifecycle, key=lambda x: x["size_gb"], reverse=True)[:10]:
        print(f"  {r['account_name']:20s} {r['bucket']:40s} {r['size_gb']:>8.2f}GB ¥{r['monthly_cost']:>7.2f}/月")

# 保存JSON
with open("/Users/dingt/s3_analysis.json", "w") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print(f"\n✅ 详细报告已保存: /Users/dingt/s3_analysis.json")
