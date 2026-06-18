# -*- coding: utf-8 -*-
"""用真实研报【按行业蒸馏 细颗粒度 指标→数据源 映射】。

和 playbook.json（LLM 先验、行业级粗映射）不同，这份从 reference_reports/ 里
真实深度研报中提取**分析师实际引用的具体数据源**——尤其图表下方「资料来源：…」那行，
以及正文「据 XX 数据」式引用——绑定到**具体的经营/行业指标**上。
产出 datasource_playbook.json：行业 → [{指标, 数据源[], 可得性, 备注}]。

流程：
  ① 读 reference_reports/ 下所有研报
  ② 每篇 → LLM 抽取 行业 + 一组 {指标, 数据源, 可得性}（只要真实引用的第三方/官方源）
  ③ 按行业分组；每行业把多篇的条目喂回 LLM 合并去重 → 干净的细映射
  ④ 写 datasource_playbook.json

用法：python distill_datasource.py
"""
import glob
import json
import os
import sys
import time
from collections import defaultdict

from dotenv import load_dotenv
from openai import APIConnectionError, APIError, OpenAI

import extract

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
REF_DIR = "reference_reports"
OUT_FILE = "datasource_playbook.json"
RAW_FILE = "datasource_raw.json"   # 断点续传：已抽取的原始结果（按文件名缓存）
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


def _chat_json(messages, temperature, retries=5):
    """带重试的 JSON 模式调用；网络抖动(连接/DNS)时退避重试，避免整跑因瞬断而崩。
    余额不足/鉴权(402/401)等非临时错误立即抛出，不空转重试。"""
    for i in range(retries):
        try:
            r = client.chat.completions.create(
                model=MODEL, temperature=temperature,
                response_format={"type": "json_object"}, messages=messages)
            return json.loads(r.choices[0].message.content)
        except APIConnectionError as e:
            if i == retries - 1:
                raise
            wait = min(5 * (i + 1), 30)
            print(f"        ⟳ 网络异常({type(e).__name__})，{wait}s 后重试({i+1}/{retries})…")
            time.sleep(wait)
        except APIError as e:
            if getattr(e, "status_code", None) in (401, 402, 403):
                raise   # 余额/鉴权问题，重试无意义，直接抛
            if i == retries - 1:
                raise
            wait = min(5 * (i + 1), 30)
            print(f"        ⟳ 接口异常({type(e).__name__})，{wait}s 后重试({i+1}/{retries})…")
            time.sleep(wait)


_EXTRACT_SYS = (
    "你是资深券商分析师。下面是一篇券商深度研报正文（含图表下方的『资料来源：…』）。"
    "请提取：①它属于哪个申万一级行业；②分析师为论证【经营/行业类】指标而**实际引用的具体外部数据源**。\n"
    "提取要求（关键）：\n"
    "- **指标要具体**：写『网站访问量/流量』『新能源车销量』『手机出货量』『酒店RevPAR』，不要写『经营数据』『行业数据』；\n"
    "- **数据源要具体到机构/产品名**：写『SimilarWeb』『乘联会』『IDC』『奥维云网』『Mysteel』，不要写『第三方机构』『行业网站』；\n"
    "- **优先从两处取真实引用**：(a) 图表下方『资料来源：XX』里出现的第三方/官方机构；(b) 正文『据 XX 数据』『XX 统计』式引用；\n"
    "- **排除**：公司自身财报/公告、Wind/iFinD/Choice/同花顺这类通用金融终端（除非它提供的是某行业专有口径数据）、纯宏观背景（GDP/CPI）、券商自身研究所测算；\n"
    "- 可得性按常识判定：免费 / 部分免费 / 付费订阅 / 不确定。\n"
    "只输出 JSON。若全篇无可提取的外部经营数据源，sources 给空数组。"
)


def _extract_one(text: str):
    user = (text[:45000] + f"\n\n申万一级行业从这里选一个：{SW31}\n"
            "输出：{\"行业\":\"..\",\"sources\":[{\"指标\":\"具体指标\",\"数据源\":\"具体机构名\","
            "\"可得性\":\"免费/部分免费/付费订阅/不确定\",\"备注\":\"该指标为何重要/易被夸大，可空\"}]}")
    d = _chat_json([{"role": "system", "content": _EXTRACT_SYS},
                    {"role": "user", "content": user}], temperature=0.2)
    return str(d.get("行业", "")).strip(), d.get("sources", [])


def _merge_industry(industry: str, items: list):
    """把某行业多篇抽出的 {指标,数据源,可得性,备注} 合并去重成干净细映射。"""
    system = (
        f"下面是从【{industry}】行业多篇真实研报里抽出的『指标→数据源』条目（可能重复/同义/颗粒不一）。"
        "请合并成一张干净的细映射表：\n"
        "- 相同/同义指标合并为一条（如『流量』『访问量』『网站访问量』合并），该指标对应的多个数据源放进数组、去重；\n"
        "- 保留具体机构名，不要泛化成『第三方机构』；同义机构名统一（如『上海有色』『SMM』取一个）；\n"
        "- 可得性取该指标各数据源里最有代表性的；备注一句话说清该指标为何要核/易被夸大。\n"
        "- 按该行业核验重要性从高到低排，最多 10 条。只输出 JSON。")
    user = (json.dumps(items, ensure_ascii=False) +
            "\n\n输出：{\"指标数据源\":[{\"指标\":\"..\",\"数据源\":[\"..\"],\"可得性\":\"..\",\"备注\":\"..\"}]}")
    d = _chat_json([{"role": "system", "content": system},
                    {"role": "user", "content": user}], temperature=0.3)
    return d.get("指标数据源", [])


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None  # 传文件名子串可只跑一篇调试
    os.makedirs(REF_DIR, exist_ok=True)
    files = [p for p in glob.glob(os.path.join(REF_DIR, "*"))
             if p.lower().endswith((".pdf", ".docx", ".txt"))]
    if only:
        files = [p for p in files if only in os.path.basename(p)]
    if not files:
        print(f"⚠️ {REF_DIR}/ 里没有匹配的研报。")
        return

    # 断点续传：已抽取的逐篇缓存 {文件名: {行业, sources}}，重跑跳过已完成、不丢成果
    raw = {}
    if not only and os.path.exists(RAW_FILE):
        try:
            raw = json.load(open(RAW_FILE, encoding="utf-8"))
            print(f"↻ 载入 checkpoint：已抽取 {len(raw)} 篇，本次跳过它们。")
        except Exception:
            raw = {}

    for p in files:
        name = os.path.basename(p)
        if name in raw and not only:
            continue
        try:
            ind, srcs = _extract_one(extract.extract_text(_F(p)))
            srcs = [s for s in srcs if s.get("数据源") and s.get("指标")]
            if ind:
                raw[name] = {"行业": ind, "sources": srcs}
                if not only:   # 每抽完一篇就落盘，网络再断也不丢前面的成果
                    json.dump(raw, open(RAW_FILE, "w", encoding="utf-8"),
                              ensure_ascii=False, indent=2)
                print(f"  ✓ {name[:30]} → 【{ind}】{len(srcs)} 条源")
                for s in srcs:
                    print(f"        · {s.get('指标','')} → {s.get('数据源','')}（{s.get('可得性','')}）")
            else:
                print(f"  ✗ {name[:30]}：未识别行业")
        except Exception as e:
            print(f"  ✗ {name[:30]} 失败：{repr(e)[:70]}")

    if only:  # 调试模式不写文件
        return

    by_industry = defaultdict(list)
    for rec in raw.values():
        by_industry[rec["行业"]].extend(rec.get("sources", []))

    print("\n按行业合并去重：")
    playbook = []
    for ind, items in by_industry.items():
        if not items:
            continue
        try:
            merged = _merge_industry(ind, items) if len(items) > 1 else [
                {"指标": s.get("指标", ""), "数据源": [s.get("数据源", "")],
                 "可得性": s.get("可得性", ""), "备注": s.get("备注", "")} for s in items]
        except Exception as e:
            print(f"  ⚠️ 【{ind}】合并失败({repr(e)[:50]})，先用原始条目兜底")
            merged = [{"指标": s.get("指标", ""), "数据源": [s.get("数据源", "")],
                       "可得性": s.get("可得性", ""), "备注": s.get("备注", "")} for s in items]
        playbook.append({"行业": ind, "指标数据源": merged,
                         "来源": f"真实研报蒸馏（{len(items)} 条原始引用合并）"})
        print(f"  【{ind}】{len(merged)} 条细映射：")
        for m in merged:
            print(f"      · {m.get('指标','')} → {'、'.join(m.get('数据源',[]))}（{m.get('可得性','')}）")

    json.dump({"playbook": playbook}, open(OUT_FILE, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"\n✅ 已写 {OUT_FILE}：{len(playbook)} 个行业有真实研报蒸馏的细映射。")


if __name__ == "__main__":
    main()
