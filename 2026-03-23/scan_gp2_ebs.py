#!/usr/bin/env python3
import boto3, json, openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from botocore.exceptions import ClientError

# 账号列表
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

# AWS 中国区 EBS 官方人民币价格 (CNY/GB/月)
# 来源: https://www.amazonaws.cn/ebs/pricing/
EBS_PRICE_CNY = {
    "cn-north-1":     {"gp2": 0.746,  "gp3": 0.5968},  # 北京
    "cn-northwest-1": {"gp2": 0.664,  "gp3": 0.5312},  # 宁夏
}

def get_price_cny(region, vol_type, size_gb):
    price = EBS_PRICE_CNY.get(region, {}).get(vol_type, 0)
    return round(price * size_gb, 2)

def get_instance_name(instance):
    if not instance:
        return ""
    for tag in (instance.get("Tags") or []):
        if tag["Key"] == "Name":
            return tag["Value"]
    return ""

account_rows = {}  # 按账号分组

for profile, account_id in PROFILES:
    print(f"扫描账号: {profile} ({account_id})")
    session = boto3.Session(profile_name=profile)
    account_rows[account_id] = []
    
    for region in REGIONS:
        try:
            ec2 = session.client("ec2", region_name=region)
            
            # 获取所有 gp2 卷
            paginator = ec2.get_paginator("describe_volumes")
            volumes = []
            for page in paginator.paginate(Filters=[{"Name": "volume-type", "Values": ["gp2"]}]):
                volumes.extend(page["Volumes"])
            
            if not volumes:
                continue
            
            # 获取所有实例信息（批量）
            instance_map = {}
            try:
                inst_paginator = ec2.get_paginator("describe_instances")
                for page in inst_paginator.paginate():
                    for r in page["Reservations"]:
                        for inst in r["Instances"]:
                            instance_map[inst["InstanceId"]] = inst
            except Exception:
                pass
            
            for vol in volumes:
                vol_id = vol["VolumeId"]
                size_gb = vol["Size"]
                
                # 找挂载的实例
                attachments = vol.get("Attachments", [])
                instance_id = attachments[0]["InstanceId"] if attachments else ""
                instance_name = get_instance_name(instance_map.get(instance_id)) if instance_id else ""
                
                gp2_cost = get_price_cny(region, "gp2", size_gb)
                gp3_cost = get_price_cny(region, "gp3", size_gb)
                saving = round(gp2_cost - gp3_cost, 2)
                
                account_rows[account_id].append([
                    account_id,
                    profile,
                    region,
                    vol_id,
                    size_gb,
                    instance_id,
                    instance_name,
                    gp2_cost,
                    gp3_cost,
                    saving,
                ])
                print(f"  {vol_id} {size_gb}GB {region} -> gp2={gp2_cost}¥ gp3={gp3_cost}¥ 节省={saving}¥")
        
        except ClientError as e:
            print(f"  [{region}] 错误: {e}")
    
    # 按容量大小排序（降序）
    account_rows[account_id].sort(key=lambda x: x[4], reverse=True)

# 写 Excel
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "EBS GP2 卷"

headers = ["账号ID", "账号名", "Region", "卷ID", "大小(GB)", "实例ID", "实例名称",
           "当前月费用(¥)", "GP3月费用(¥)", "预计节省月费用(¥)"]

# 表头样式
header_fill = PatternFill("solid", fgColor="366092")
header_font = Font(bold=True, color="FFFFFF")
for col, h in enumerate(headers, 1):
    cell = ws.cell(row=1, column=col, value=h)
    cell.fill = header_fill
    cell.font = header_font
    cell.alignment = Alignment(horizontal="center")

# 账号底色交替
bg_colors = ["E8F4F8", "FFF4E6", "F0F8E8", "FCE8F3", "E8E8F8", "FFF0E8", "E8F8F0", "F8E8E8", "F0E8F8", "E8F8F8"]
current_row = 2
total_count = 0

for idx, (account_id, rows) in enumerate(account_rows.items()):
    if not rows:
        continue
    
    bg_color = bg_colors[idx % len(bg_colors)]
    fill = PatternFill("solid", fgColor=bg_color)
    
    for row_data in rows:
        # 未挂载处理
        if not row_data[5]:  # 实例ID为空
            row_data[5] = "未挂载"
            row_data[6] = ""
        
        ws.append(row_data)
        
        # 应用底色
        for col in range(1, 11):
            ws.cell(row=current_row, column=col).fill = fill
        
        # 合并未挂载的实例ID和实例名称列
        if row_data[5] == "未挂载":
            ws.merge_cells(f"F{current_row}:G{current_row}")
            ws.cell(row=current_row, column=6).alignment = Alignment(horizontal="center")
        
        current_row += 1
        total_count += 1

# 调整列宽
col_widths = [16, 20, 18, 24, 10, 22, 20, 16, 14, 18]
for i, w in enumerate(col_widths, 1):
    ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

# 汇总行
if total_count > 0:
    total_row = current_row
    ws.cell(row=total_row, column=7, value="合计").font = Font(bold=True)
    for col_idx, col_name in [(8, "H"), (9, "I"), (10, "J")]:
        ws.cell(row=total_row, column=col_idx,
                value=f"=SUM({col_name}2:{col_name}{total_row-1})").font = Font(bold=True)

output = "/Users/dingt/ebs_gp2_report.xlsx"
wb.save(output)
print(f"\n✅ 报告已保存: {output}")
print(f"共找到 {total_count} 个 gp2 卷")
