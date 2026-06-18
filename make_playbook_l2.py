# -*- coding: utf-8 -*-
"""全行业 playbook —— 申万二级（131 个）粒度。

分类清单来自 akshare 官方申万二级（权威，不让 LLM 编分类）；
每个二级行业的「另类数据源」由 DeepSeek(deepseek-chat) 分批生成。
输出 playbook_l2.json + playbook_l2.md（按申万一级分组）。
"""
import json
import os
import sys
import time

import akshare as ak
import warnings
from dotenv import load_dotenv
from openai import OpenAI

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# —— 1) 拉官方申万二级清单 ——
sw2 = ak.sw_index_second_info()[["行业名称", "上级行业"]]
sw2 = sw2.sort_values("上级行业").reset_index(drop=True)
INDUSTRIES = list(zip(sw2["行业名称"], sw2["上级行业"]))
print(f"官方申万二级行业 {len(INDUSTRIES)} 个，开始生成另类数据源...")

SYSTEM = (
    "你是资深卖方证券分析师，精通各细分行业的【另类数据(alternative data)】惯例——分析师"
    "用来交叉验证上市公司管理层经营叙事的第三方数据源。只输出 JSON，务实、贴合中国 A 股研究。"
    "若某细分行业核心看财务/监管数据、另类数据应用有限，请在备注里如实说明，数据源可只给1个或留监管口径。"
)


def gen_batch(batch):
    listing = "\n".join([f"- {n}（所属申万一级：{p}）" for n, p in batch])
    user = (
        "为以下申万二级行业各生成一条记录：\n" + listing + "\n\n"
        "字段：行业（=二级名）、所属一级、易被夸大的经营指标(2-3个)、"
        "公认数据源(1-4个，每个含 名称 与 可得性[免费/部分免费/付费订阅])、备注(一句)。\n"
        "输出：{\"playbook\":[{\"行业\":\"..\",\"所属一级\":\"..\",\"易被夸大的经营指标\":[..],"
        "\"公认数据源\":[{\"名称\":\"..\",\"可得性\":\"..\"}],\"备注\":\"..\"}]}"
    )
    for attempt in range(3):
        try:
            r = client.chat.completions.create(
                model=MODEL, temperature=0.3, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            )
            return json.loads(r.choices[0].message.content)["playbook"]
        except Exception as e:
            print(f"  批次重试({attempt+1}): {repr(e)[:80]}")
            time.sleep(2)
    return []


BATCH = 8
rows = []
for i in range(0, len(INDUSTRIES), BATCH):
    batch = INDUSTRIES[i:i + BATCH]
    rows.extend(gen_batch(batch))
    print(f"  进度 {min(i+BATCH, len(INDUSTRIES))}/{len(INDUSTRIES)}")

json.dump({"playbook": rows}, open("playbook_l2.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)

# —— 渲染 markdown：按一级分组 ——
from collections import OrderedDict
groups = OrderedDict()
for r in rows:
    groups.setdefault(r.get("所属一级", "其他"), []).append(r)

lines = ["# 全行业另类数据源 Playbook（申万二级 · 131 行业）",
         f"> 分类=akshare 官方申万二级；数据源由 LLM（{MODEL}）起草，**需分析师校准**。",
         f"> 共 {len(rows)} 个二级行业，按申万一级分组。", ""]
for first, items in groups.items():
    lines.append(f"# 【{first}】")
    for r in items:
        lines.append(f"## {r['行业']}")
        lines.append(f"- 易被夸大：{'、'.join(r.get('易被夸大的经营指标', []))}")
        srcs = "；".join([f"{s['名称']}（{s['可得性']}）" for s in r.get('公认数据源', [])])
        lines.append(f"- 数据源：{srcs}")
        if r.get("备注"):
            lines.append(f"- 备注：{r['备注']}")
        lines.append("")
open("playbook_l2.md", "w", encoding="utf-8").write("\n".join(lines))

print(f"\n[模型] {MODEL} | 已生成 {len(rows)}/{len(INDUSTRIES)} 个二级行业 → playbook_l2.json / playbook_l2.md")
