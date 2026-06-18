# -*- coding: utf-8 -*-
"""研报观点核验 Agent（最小闭环）

输入：一份会议纪要 + 公司代码
流程：
  ① 观点抽取与分类（LLM）：从纪要里抽出观点，分成 财务可核验 / 前瞻可对照 / 纯一手
  ② 核验循环（LLM + 工具，function calling）：对可核验观点自主调 akshare 拉真实数据，
     判定 印证 / 矛盾 / 部分矛盾 / 合理 / 数据不足待补充 / 一手无法核验
  ③ 渲染：输出带【结论标签 + 数据依据 + 出处】的研报核验初稿（report.md）

用法：python agent.py
"""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv
from openai import OpenAI

import datasources
import tools

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

CANON = ("营业总收入, 归母净利润, 毛利率, 销售净利率, 净资产收益率(ROE), "
         "营业总收入增长率, 归属母公司净利润增长率, 资产负债率, 存货周转率, 经营现金流量净额")


# ============ 数据源 playbook（行业 → 易夸大指标 + 公认数据源/可得性）============
def _load_playbook() -> dict:
    """读 playbook.json，建 行业→条目 的映射。失败返回空 dict（不阻断主流程）。"""
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "playbook.json")
        rows = json.load(open(path, encoding="utf-8"))["playbook"]
        return {r["行业"]: r for r in rows}
    except Exception as e:
        print(f"[playbook] 载入失败: {e}")
        return {}


_PLAYBOOK = _load_playbook()


def _playbook_hint(industry: str) -> str:
    """给某行业拼一段"经营类观点该去哪个数据源核实"的提示，注入子 agent。
    免费源标可直接查、付费源标建议渠道；财务接口取不到时据此给具体建议而非空泛"待补充"。"""
    row = _PLAYBOOK.get((industry or "").strip())
    if not row:
        return ""
    metrics = "、".join(row.get("易被夸大的经营指标", []))
    srcs = []
    for s in row.get("公认数据源", []):
        srcs.append(f"{s.get('名称', '')}（{s.get('可得性', '')}）")
    note = row.get("备注", "")
    parts = [f"\n\n【{industry} 行业数据源 playbook（核验经营类观点时参考）】"]
    if metrics:
        parts.append(f"- 该行业易被管理层夸大的经营指标：{metrics}；遇到这类观点要尤其警惕。")
    if srcs:
        parts.append("- 公认第三方数据源（含可得性）：" + "；".join(srcs) + "。")
        parts.append("- 若 akshare 财务/估值接口取不到该经营数据：**不要只写『数据不足待补充』**，"
                     "而要在点评里**指名**上面对应的数据源建议分析师核实——"
                     "免费源写『建议查 XX（免费可得）核实』，付费源写『建议通过 XX（付费数据源）核实』。")
    if note:
        parts.append(f"- 交叉验证提示：{note}")
    return "\n".join(parts)


def _load_json(text: str) -> dict:
    """从模型输出里宽松提取 JSON；失败返回 {} 而不抛异常。"""
    try:
        t = (text or "").strip()
        if t.startswith("```"):
            t = t.split("```")[1].lstrip("json").strip()
        s, e = t.find("{"), t.rfind("}")
        return json.loads(t[s:e + 1])
    except Exception:
        return {}


# ============ ⓪ 自动识别公司 ============
def detect_company(minutes: str) -> dict:
    """从纪要里识别这是关于哪家 A 股上市公司，返回 {company, symbol}。
    优先用 LLM 给出代码（它知道知名公司代码），缺失时回退 akshare 名称表查询。"""
    sw31 = ("农林牧渔/基础化工/钢铁/有色金属/电子/家用电器/食品饮料/纺织服饰/轻工制造/医药生物/"
            "公用事业/交通运输/房地产/商贸零售/社会服务/综合/建筑材料/建筑装饰/电力设备/国防军工/"
            "计算机/传媒/通信/银行/非银金融/汽车/机械设备/煤炭/石油石化/环保/美容护理")
    system = "你是金融助手。判断下面的调研纪要主要关于哪一家中国 A 股上市公司。只输出 JSON。"
    user = (minutes[:3000] +
            "\n\n输出 JSON：{\"company\":\"公司简称(如 焦点科技)\","
            "\"symbol\":\"股票代码：A股填6位、港股填5位(如腾讯00700、华住01179)，不确定填空字符串\","
            f"\"industry\":\"该公司所属申万一级行业，必须从这里选一个：{sw31}\"}}")
    try:
        resp = client.chat.completions.create(
            model=MODEL, temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        d = json.loads(resp.choices[0].message.content)
        company = str(d.get("company", "")).strip()
        symbol = re.sub(r"\D", "", str(d.get("symbol", "")))
        if not symbol and company:
            symbol = tools.resolve_symbol(company)  # 仅 A 股名单回退
        if symbol and len(symbol) < 6:
            symbol = symbol.zfill(5)   # 港股补足 5 位
        elif len(symbol) > 6:
            symbol = symbol[:6]
        return {"company": company, "symbol": symbol, "industry": str(d.get("industry", "")).strip()}
    except Exception as e:
        print(f"[detect_company] 失败: {e}")
        return {"company": "", "symbol": "", "industry": ""}


# ============ ① 观点抽取与分类 ============
def extract_claims(minutes: str, company: str) -> list:
    system = (
        "你是券商研报助手。下面是一份或多份调研会议纪要（可能来自不同日期/不同访谈对象，"
        "已用「【纪要：文件名】」分隔）。请综合所有纪要，抽取其中管理层/公司的【关键观点】，"
        "相近观点合并去重；若不同纪要存在相互矛盾的说法，请分别列出并各自标注。只输出 JSON。\n"
        "分类标准：\n"
        "- 财务可核验：涉及营收/利润/毛利率/净利率/ROE/负债率等可在公开财报核对的表述；\n"
        "- 前瞻可对照：对未来的指引（如产能/出货翻倍），公开财报没有直接数据，但可对照历史趋势判断是否激进；\n"
        "- 纯一手：未披露的一手消息（如未公告的合作/订单），无任何公开数据可核验。\n"
        f"对'财务可核验'观点，给出建议核验的指标名（尽量取自：{CANON}）。"
    )
    user = (f"公司：{company}\n\n纪要全文：\n{minutes}\n\n"
            "输出 JSON：{\"claims\":[{\"id\":1,\"观点\":\"...\",\"类型\":\"财务可核验/前瞻可对照/纯一手\","
            "\"建议指标\":\"无或指标名\"}]}")
    resp = client.chat.completions.create(
        model=MODEL, temperature=0.2,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return _load_json(resp.choices[0].message.content)["claims"]


# ============ ② 核验：每观点一个"子 agent"（带预算）；观点间并行、观点内工具并发 ============
# 工具集不再写死：由 datasources.build_toolset(sources_config) 按用户启用的数据源动态拼出。
PER_CLAIM_BUDGET = 5        # 每个观点最多几轮取数（反思的硬上限）
CLAIM_CONCURRENCY = 3       # 观点间并行度（限并发防限流）


def _run_tool(call, symbol, tool_funcs):
    """执行一个工具调用，返回 (tool_call_id, 结果JSON字符串)。"""
    fn = tool_funcs.get(call.function.name)
    try:
        args = json.loads(call.function.arguments or "{}")
        args.setdefault("symbol", symbol)
        res = fn(**args) if fn else {"error": "unknown tool"}
    except Exception as e:
        res = {"error": repr(e)[:120]}
    return call.id, json.dumps(res, ensure_ascii=False)


# 财务/估值类工具的序列由专门的财务图表负责，不在此重复抓
_SKIP_SERIES_TOOLS = {"get_financial_metric", "get_valuation", "get_tushare_fina_indicator"}


def _series_from_tool_result(name: str, content: str):
    """从【非财务】数据源工具的返回里尽力抽一段时间序列(period→value)，用于画"经营指标交叉验证"图。
    命中返回 {"来源", "points":[[期, 值], ...]}；抽不到返回 None。"""
    if name in _SKIP_SERIES_TOOLS:
        return None
    try:
        obj = json.loads(content)
    except Exception:
        return None
    if not isinstance(obj, dict) or obj.get("error"):
        return None
    source = obj.get("来源") or name

    def _to_points(lst):
        pts = []
        for it in lst:
            if not isinstance(it, dict):
                continue
            per, val = None, None
            for k, v in it.items():
                ks = str(k).lower()
                if per is None and any(t in ks for t in
                                       ("date", "month", "time", "day", "报告期", "期", "年", "月")):
                    per = str(v)
                elif val is None and isinstance(v, (int, float)) and not isinstance(v, bool):
                    val = float(v)
                elif val is None and isinstance(v, str):
                    try:
                        val = float(v.replace(",", "").replace("%", ""))
                    except ValueError:
                        pass
            if per is not None and val is not None:
                pts.append([per, val])
        return pts

    for v in obj.values():
        if isinstance(v, list) and len(v) >= 2:
            pts = _to_points(v)
            if len(pts) >= 2:
                return {"来源": source, "points": pts}
    return None


def _verify_one_claim(claim: dict, company: str, symbol: str, pb_hint: str,
                      tool_specs: list, tool_funcs: dict) -> dict:
    """一个观点的子 agent：带预算的工具循环 + 明确的完成/放弃标准。"""
    tool_names = "、".join(t["function"]["name"] for t in tool_specs) or "（无可用数据工具）"
    system = (
        f"你在核验关于 {company}（{symbol}）的【一条】观点：\n"
        f"观点：「{claim.get('观点', '')}」（类型：{claim.get('类型', '')}）\n\n"
        f"本次可用的数据工具：{tool_names}。用工具拉真实数据来判断。"
        "规则（这是你的完成/放弃标准，严格执行）：\n"
        "- 财务可核验：调 get_financial_metric 取相关指标；金额是【年内累计值】，比增长用同比；"
        "**取到能判断方向/水平的数据(一般核心指标≥4期)就停，不要过度取数**；多个数据工具时可交叉印证；\n"
        "- 估值类（贵不贵/PE/PB）：调 get_valuation；\n"
        "- 流量/访问量类且有相应工具(如 get_website_visits)：调它核验；\n"
        "- 前瞻可对照：取相关历史趋势，判断目标是否激进/合理；\n"
        "- 【放弃标准】若是经营数据(产能/会员等)、现有工具都取不到：**不要反复试**，"
        "直接结论『数据不足待补充』，并在点评里**指名**建议的数据源（见下方 playbook）；\n"
        "- 纯一手(未披露消息)：无需调工具，直接『一手无法核验』。\n"
        "核验完成后，只输出该观点结论 JSON，不再调工具。"
        + pb_hint
    )
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": "开始核验这条观点。"}]
    captured = None     # 抓到的经营指标时间序列（来自外部数据源，用于画交叉验证图）
    for _ in range(PER_CLAIM_BUDGET):
        kw = {"tools": tool_specs} if tool_specs else {}
        resp = client.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.2, max_tokens=1500, **kw)
        msg = resp.choices[0].message
        messages.append(msg.model_dump(exclude_none=True))
        if not msg.tool_calls:
            v = _final_one_claim(messages, claim)
            if captured:
                v["证据"] = captured
            return v
        # 观点内多个工具调用并发执行
        name_by_id = {c.id: c.function.name for c in msg.tool_calls}
        with ThreadPoolExecutor(max_workers=4) as ex:
            for cid, content in ex.map(lambda c: _run_tool(c, symbol, tool_funcs), msg.tool_calls):
                messages.append({"role": "tool", "tool_call_id": cid, "content": content})
                if captured is None:
                    s = _series_from_tool_result(name_by_id.get(cid, ""), content)
                    if s:
                        s["指标"] = claim.get("观点", "")[:24]
                        captured = s
    # 预算用尽兜底
    v = {"观点": claim.get("观点", ""), "类型": claim.get("类型", ""),
         "结论": "数据不足待补充", "数据依据": "", "点评": "取数预算用尽，建议人工核实"}
    if captured:
        v["证据"] = captured
    return v


def _final_one_claim(messages: list, claim: dict) -> dict:
    """子 agent 收尾：JSON 模式输出该观点结论。"""
    fmsgs = messages + [{"role": "user", "content":
        "只输出该观点最终结论 JSON：{\"观点\":\"..\",\"类型\":\"..\","
        "\"结论\":\"印证/矛盾/部分矛盾/合理/数据不足待补充/一手无法核验\","
        "\"数据依据\":\"引用你取到的真实数字\",\"点评\":\"一句话\"}"}]
    fr = client.chat.completions.create(
        model=MODEL, messages=fmsgs, temperature=0.2,
        response_format={"type": "json_object"}, max_tokens=1200)
    d = _load_json(fr.choices[0].message.content)
    d.setdefault("观点", claim.get("观点", ""))
    d.setdefault("类型", claim.get("类型", ""))
    d.setdefault("结论", "数据不足待补充")
    return d


def verify(claims: list, company: str, symbol: str, industry: str = "", on_event=None,
           sources_config: dict = None, max_workers: int = CLAIM_CONCURRENCY) -> list:
    """编排：每个观点派一个子 agent 核验，观点间并行（限并发），按原顺序汇总。
    - industry 命中 playbook 时，把"经营类观点该去哪个数据源核实"注入每个子 agent；
    - sources_config 决定本次可用工具集（用户在前端启用的数据源），akshare 恒开。"""
    pb_hint = _playbook_hint(industry)
    tool_specs, tool_funcs, enabled = datasources.build_toolset(sources_config)
    if on_event:
        on_event(f"已启用数据源：{('、'.join(enabled)) or 'akshare'}")
    verdicts = [None] * len(claims)
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_verify_one_claim, c, company, symbol, pb_hint, tool_specs, tool_funcs): i
                for i, c in enumerate(claims)}
        done = 0
        for fut in as_completed(futs):
            i = futs[fut]
            try:
                verdicts[i] = fut.result()
            except Exception as e:
                verdicts[i] = {"观点": claims[i].get("观点", ""), "类型": claims[i].get("类型", ""),
                               "结论": "数据不足待补充", "数据依据": "", "点评": f"核验出错：{repr(e)[:60]}"}
            verdicts[i]["id"] = i + 1
            done += 1
            if on_event:
                on_event(f"已完成 {done}/{len(claims)}：{verdicts[i].get('观点','')[:16]}… → {verdicts[i].get('结论','')}")
    return verdicts




# ============ ③ 渲染报告 ============
_TAG = {"印证": "✅ 印证", "矛盾": "❌ 矛盾", "部分矛盾": "⚠️ 部分矛盾",
        "合理": "🟢 合理", "数据不足待补充": "❓ 数据不足·待补充", "一手无法核验": "🔒 一手观点·无法核验"}


def render(company: str, symbol: str, verdicts: list) -> str:
    lines = [f"# {company}（{symbol}）调研观点核验初稿", "",
             "> 由观点核验 Agent 自动生成：观点来自纪要（一手），数据来自公开财报（akshare）。",
             "> 每条观点已用硬数据交叉核验，结论与依据如下，供分析师复核。", ""]
    for v in verdicts:
        lines.append(f"### {v.get('id')}. {v.get('观点','')}")
        lines.append(f"- **核验结论**：{_TAG.get(v.get('结论',''), v.get('结论',''))}　|　类型：{v.get('类型','')}")
        if v.get("数据依据"):
            lines.append(f"- **数据依据**：{v['数据依据']}")
        if v.get("点评"):
            lines.append(f"- **点评**：{v['点评']}")
        lines.append("")
    return "\n".join(lines)


def main():
    minutes = open("sample_minutes.txt", encoding="utf-8").read()

    print("⓪ 识别公司/行业...")
    det = detect_company(minutes)
    company = det.get("company") or "宁德时代"
    symbol = det.get("symbol") or "300750"
    industry = det.get("industry", "")
    print(f"   {company}（{symbol}）· 行业：{industry or '未识别'}")

    print("\n① 抽取观点中...")
    claims = extract_claims(minutes, company)
    for c in claims:
        print(f"   - [{c['类型']}] {c['观点']}")

    print("\n② 核验循环（自主调数据工具）...")
    verdicts = verify(claims, company, symbol, industry)

    print("\n③ 生成 Word 研报 研报.docx")
    import report_writer
    data = report_writer.build_docx(company, symbol, verdicts)
    open("研报.docx", "wb").write(data)
    # 同时留一份 markdown 备查
    open("report.md", "w", encoding="utf-8").write(render(company, symbol, verdicts))
    print(f"   已生成 研报.docx（{round(len(data)/1024,1)} KB）+ report.md")


if __name__ == "__main__":
    main()
