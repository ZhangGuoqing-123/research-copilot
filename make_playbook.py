# -*- coding: utf-8 -*-
"""让 LLM 起草「行业 → 另类数据源」playbook —— 全行业版（申万一级 31 个行业）。

分批调用 DeepSeek（每批若干行业）再合并，避免一次性输出过长被截断。
模型 = .env 里的 DEEPSEEK_MODEL（deepseek-chat）。输出 playbook.json + playbook.md。
"""
import json
import os
import sys
import time

from dotenv import load_dotenv
from openai import OpenAI

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# 申万一级 31 个行业
SECTORS = [
    "农林牧渔", "基础化工", "钢铁", "有色金属", "电子", "家用电器", "食品饮料",
    "纺织服饰", "轻工制造", "医药生物", "公用事业", "交通运输", "房地产",
    "商贸零售", "社会服务", "综合", "建筑材料", "建筑装饰", "电力设备",
    "国防军工", "计算机", "传媒", "通信", "银行", "非银金融", "汽车",
    "机械设备", "煤炭", "石油石化", "环保", "美容护理",
]

SYSTEM = (
    "你是资深卖方证券分析师，精通各行业的【另类数据(alternative data)】惯例——即分析师"
    "用来交叉验证上市公司管理层经营叙事的第三方数据源。只输出 JSON，务实、贴合中国 A 股研究实际。"
    "若某行业（如银行/公用事业）核心看财务或监管数据、另类数据应用有限，请如实在备注里说明。"
)


def gen_batch(sectors: list) -> list:
    user = (
        "为以下行业各生成一条记录：" + "、".join(sectors) + "。\n"
        "字段：\n"
        "- 行业\n"
        "- 易被夸大的经营指标：管理层爱吹、但财报里没有的自报指标（2-3个）\n"
        "- 公认数据源：分析师交叉验证会用的第三方源，每个含 名称 和 可得性"
        "（枚举：免费 / 部分免费 / 付费订阅）（2-4个）\n"
        "- 备注：一句使用提示\n"
        "输出：{\"playbook\":[{\"行业\":\"...\",\"易被夸大的经营指标\":[...],"
        "\"公认数据源\":[{\"名称\":\"...\",\"可得性\":\"...\"}],\"备注\":\"...\"}]}"
    )
    for attempt in range(3):
        try:
            resp = client.chat.completions.create(
                model=MODEL, temperature=0.3,
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": SYSTEM},
                          {"role": "user", "content": user}],
            )
            return json.loads(resp.choices[0].message.content)["playbook"]
        except Exception as e:
            print(f"  批次重试({attempt+1}): {repr(e)[:80]}")
            time.sleep(2)
    return []


BATCH = 8
all_rows = []
for i in range(0, len(SECTORS), BATCH):
    batch = SECTORS[i:i + BATCH]
    print(f"生成中：{'、'.join(batch)}")
    all_rows.extend(gen_batch(batch))

data = {"playbook": all_rows}
json.dump(data, open("playbook.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

lines = ["# 行业 → 另类数据源 Playbook（全行业·申万一级）",
         f"> 由 LLM（{MODEL}）起草，**需分析师校准**：vendor 可能过时/不准，可得性请按自身权限核实。",
         f"> 共 {len(all_rows)} 个行业。", ""]
for row in all_rows:
    lines.append(f"## {row['行业']}")
    lines.append(f"- **易被夸大的经营指标**：{'、'.join(row.get('易被夸大的经营指标', []))}")
    lines.append("- **公认数据源**：")
    for s in row.get("公认数据源", []):
        lines.append(f"  - {s['名称']}（{s['可得性']}）")
    if row.get("备注"):
        lines.append(f"- 备注：{row['备注']}")
    lines.append("")
open("playbook.md", "w", encoding="utf-8").write("\n".join(lines))

print(f"\n[模型] {MODEL} | 已生成 {len(all_rows)}/{len(SECTORS)} 个行业 → playbook.json / playbook.md")
