# -*- coding: utf-8 -*-
"""「行业 → 研报板块结构」映射表（申万一级 31 行业）。

不同行业研报结构不同（有色=供需两侧、消费=渠道动销、银行=息差资产质量…）。
先用 LLM 先验生成每个行业的典型结构打底；用户有真实范例时再用 distill_structure 覆盖。
产出 structure_playbook.json，report_writer 按识别到的行业取对应结构。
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

SECTORS = [
    "农林牧渔", "基础化工", "钢铁", "有色金属", "电子", "家用电器", "食品饮料",
    "纺织服饰", "轻工制造", "医药生物", "公用事业", "交通运输", "房地产",
    "商贸零售", "社会服务", "综合", "建筑材料", "建筑装饰", "电力设备",
    "国防军工", "计算机", "传媒", "通信", "银行", "非银金融", "汽车",
    "机械设备", "煤炭", "石油石化", "环保", "美容护理",
]

SYSTEM = (
    "你是资深卖方分析师，精通各行业研报的写作范式。给定行业，请给出该行业【深度/调研研报】"
    "的典型板块结构——分析师通常怎么组织这类公司的报告，要体现行业特性。"
    "例如：有色/周期品常按『供给侧—需求侧—价格与库存—盈利弹性』展开；消费品常按"
    "『渠道与动销—产品与品牌—盈利能力』；科技/计算机常按『产品与技术—下游需求—竞争格局』。"
    "只输出 JSON，务实贴合中国 A 股研究。"
)


def gen_batch(batch):
    user = ("为以下行业各给出研报典型板块结构：" + "、".join(batch) + "\n"
            "每个行业 5-7 个板块，板块名要体现行业特性，并各配一句话说明该板块写什么。\n"
            "输出：{\"playbook\":[{\"行业\":\"..\",\"结构\":[{\"板块\":\"..\",\"说明\":\"..\"}]}]}")
    for attempt in range(3):
        try:
            r = client.chat.completions.create(
                model=MODEL, temperature=0.3, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
            return json.loads(r.choices[0].message.content)["playbook"]
        except Exception as e:
            print(f"  重试({attempt+1}): {repr(e)[:70]}"); time.sleep(2)
    return []


BATCH = 8
rows = []
for i in range(0, len(SECTORS), BATCH):
    rows.extend(gen_batch(SECTORS[i:i + BATCH]))
    print(f"  进度 {min(i+BATCH, len(SECTORS))}/{len(SECTORS)}")

json.dump({"playbook": rows}, open("structure_playbook.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)

lines = [f"# 行业 → 研报板块结构（申万一级，LLM 先验版，可用真实研报校准）", ""]
for r in rows:
    lines.append(f"## {r['行业']}")
    for s in r.get("结构", []):
        lines.append(f"- **{s['板块']}**：{s.get('说明', '')}")
    lines.append("")
open("structure_playbook.md", "w", encoding="utf-8").write("\n".join(lines))
print(f"\n[模型] {MODEL} | 已生成 {len(rows)}/{len(SECTORS)} 行业结构 → structure_playbook.json / .md")
