# -*- coding: utf-8 -*-
"""用真实研报【按行业蒸馏】研报结构（多篇取共性版）。

流程：
  ① 读 reference_reports/ 下所有研报（不用分文件夹）
  ② 每篇 → LLM 识别申万一级行业 + 提取【通用板块类型】（不照抄公司特有小标题）
  ③ 按行业分组；每个行业若有多篇 → 蒸馏出共性结构；只有1篇 → 直接用
  ④ 覆盖 structure_playbook.json 里对应行业的结构（真实研报 > LLM 先验）

用法：把研报(PDF/Word/txt)放进 reference_reports/，然后 python distill_structure.py
"""
import glob
import json
import os
import sys
from collections import defaultdict

from dotenv import load_dotenv
from openai import OpenAI

import extract

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
REF_DIR = "reference_reports"
PB_FILE = "structure_playbook.json"
SW31 = ("农林牧渔/基础化工/钢铁/有色金属/电子/家用电器/食品饮料/纺织服饰/轻工制造/医药生物/"
        "公用事业/交通运输/房地产/商贸零售/社会服务/综合/建筑材料/建筑装饰/电力设备/国防军工/"
        "计算机/传媒/通信/银行/非银金融/汽车/机械设备/煤炭/石油石化/环保/美容护理")


class _F:
    def __init__(self, path):
        self.name = os.path.basename(path)
        self._d = open(path, "rb").read()

    def read(self):
        return self._d

    def seek(self, *_):
        pass


def _extract_one(text: str):
    system = ("你是资深券商分析师。下面是一篇券商研报正文。请：①判断它属于哪个申万一级行业；"
              "②提取它的板块结构——**板块名要用通用类型**（如：公司概况/主营业务/管理层/行业分析/"
              "竞争格局/竞争优势/成长性/盈利预测/估值/风险提示 等），**不要照抄报告里带具体公司内容"
              "的小标题**（如『煤制乙二醇项目业绩有望超预期』要归纳成『核心业务分析』）。按顺序。"
              "跳过封面/评级表/免责声明。只输出 JSON。")
    user = (text[:45000] + f"\n\n申万一级行业从这里选一个：{SW31}\n"
            "输出：{\"行业\":\"..\",\"sections\":[{\"板块\":\"通用类型名\",\"说明\":\"该板块写什么\"}]}")
    r = client.chat.completions.create(
        model=MODEL, temperature=0.2, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    d = json.loads(r.choices[0].message.content)
    return str(d.get("行业", "")).strip(), d.get("sections", [])


def _distill_common(industry: str, reports: list):
    """多篇 → 共性结构。reports: [[{板块,说明},...], ...]"""
    system = (f"下面是【{industry}】行业多篇研报各自的板块结构。请提炼共性，给出该行业研报的"
              "【通用板块结构】：哪些板块大多数都有、典型先后顺序。板块名用通用类型，综合不照搬某一篇。"
              "只输出 JSON。")
    user = (json.dumps(reports, ensure_ascii=False) +
            "\n\n输出：{\"sections\":[{\"板块\":\"..\",\"说明\":\"..\"}]}")
    r = client.chat.completions.create(
        model=MODEL, temperature=0.3, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return json.loads(r.choices[0].message.content).get("sections", [])


def main():
    os.makedirs(REF_DIR, exist_ok=True)
    files = [p for p in glob.glob(os.path.join(REF_DIR, "*"))
             if p.lower().endswith((".pdf", ".docx", ".txt"))]
    if not files:
        print(f"⚠️ {REF_DIR}/ 里没有研报。把 PDF/Word 丢进去再跑（不用分文件夹）。")
        return

    by_industry = defaultdict(list)
    for p in files:
        name = os.path.basename(p)
        try:
            ind, secs = _extract_one(extract.extract_text(_F(p)))
            if ind and secs:
                by_industry[ind].append(secs)
                print(f"  ✓ {name[:34]} → 【{ind}】{len(secs)}板块")
            else:
                print(f"  ✗ {name[:34]}：未提取到")
        except Exception as e:
            print(f"  ✗ {name[:34]} 失败：{repr(e)[:70]}")

    pb = {"playbook": []}
    if os.path.exists(PB_FILE):
        pb = json.load(open(PB_FILE, encoding="utf-8"))
    pbmap = {r["行业"]: r for r in pb.get("playbook", [])}

    print("\n按行业蒸馏：")
    for ind, reports in by_industry.items():
        if len(reports) >= 2:
            secs = _distill_common(ind, reports)
            src = f"真实研报蒸馏（{len(reports)}篇取共性）"
        else:
            secs = reports[0]
            src = "真实研报（1篇）"
        if secs:
            pbmap[ind] = {"行业": ind, "结构": secs, "来源": src}
            print(f"  【{ind}】{src} → " + " → ".join(s["板块"] for s in secs))

    pb["playbook"] = list(pbmap.values())
    json.dump(pb, open(PB_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n✅ 已更新 {PB_FILE}：{len(by_industry)} 个行业用真实研报校准。")


if __name__ == "__main__":
    main()
