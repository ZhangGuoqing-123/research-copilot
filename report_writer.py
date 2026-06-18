# -*- coding: utf-8 -*-
"""成文：把「管理层观点 + 数据核对结果」写成一篇真正的【调研点评】研报。

两层分开：
- 正文：干净、专业、有判断的研报（真研报结构 + 具体小标题，零元话术；管理层说法与数据
  冲突时以核实后的真实数据为准来写）。
- 分析师核对附注：单独成段、明确标注「非正文/定稿前删除」，把背离项与待渠道核实项列给
  分析师，给出三个处理选项。决策权留分析师。
"""
import io
import json
import os
import re
from functools import lru_cache

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml.ns import qn
from dotenv import load_dotenv
from openai import OpenAI

import tools  # 取真实财务/估值数据建表

load_dotenv()
_client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# 研报正文改用千问写（中文长文写作更好）；无 QWEN_API_KEY 时回退 DeepSeek
if os.environ.get("QWEN_API_KEY"):
    _writer = OpenAI(
        api_key=os.environ["QWEN_API_KEY"],
        base_url=os.environ.get("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    )
    _WRITER_MODEL = os.environ.get("QWEN_MODEL", "qwen-max")
else:
    _writer, _WRITER_MODEL = _client, _MODEL

_RED = RGBColor(0xC0, 0x39, 0x2B)
_NAVY = RGBColor(0x1F, 0x3B, 0x57)
_GREY = RGBColor(0x80, 0x80, 0x80)

_DIVERGE = {"矛盾", "部分矛盾"}
_PENDING = {"数据不足待补充", "一手无法核验"}


def _structure_hint(industry: str = "") -> str:
    """结构来源优先级：① 行业专属结构(structure_playbook.json) → ② 真实研报蒸馏(structure.json)
    → ③ 通用默认。不同行业研报结构不同，故优先按行业取。"""
    # ① 行业专属结构
    if industry and os.path.exists("structure_playbook.json"):
        try:
            pb = json.load(open("structure_playbook.json", encoding="utf-8")).get("playbook", [])
            for r in pb:
                if r.get("行业") == industry and r.get("结构"):
                    items = "；".join(f"{s['板块']}（{s.get('说明', '')}）" for s in r["结构"])
                    return (f"1. 本公司属【{industry}】行业，请按该行业研报的典型结构组织"
                            f"（可按公司实际灵活增删，不要生搬）：{items}。每个板块下用反映公司具体看点的小标题。\n")
        except Exception:
            pass
    # ② 用户蒸馏的通用结构
    if os.path.exists("structure.json"):
        try:
            cs = json.load(open("structure.json", encoding="utf-8")).get("common_structure", [])
            if cs:
                items = "；".join(f"{s['板块']}（{s.get('说明', '')}）" for s in cs)
                return ("1. 按以下【从真实研报蒸馏出的板块结构】组织（可灵活增删，不要生搬）："
                        + items + "。每个板块下用反映公司具体看点的小标题。\n")
        except Exception:
            pass
    # ③ 默认
    return ("1. 开头写【投资要点】（3-5 条凝练判断）；正文用**主题明确、反映公司具体看点的小标题**"
            "分段论证；结尾写【风险提示】。\n")


def _compose_body(company: str, symbol: str, verdicts: list, industry: str = "",
                  valuation: dict = None) -> str:
    """LLM 写研报正文（干净、专业、无元话术）。"""
    system = (
        "你是顶尖券商的资深行业分析师，根据一次公司调研撰写一篇【调研点评】研报。"
        "严格按真实卖方研报的写法：\n"
        + _structure_hint(industry) +
        "2. **小标题必须具体**，例如『Q1 业绩超预期，跨境电商主业延续高增』『AI 产品贡献增量，"
        "打开第二成长曲线』；**严禁使用『调研核心信息』『核心逻辑』『数据核验』这类空泛或"
        "过程性标题**。\n"
        "3. 语气专业、自信、有判断，面向买方客户写作。\n"
        "4. **严禁任何元话术**：绝不出现『核验/无法核验/数据存疑/本系统/公开数据无法直接核对/"
        "待核实/交叉验证』等字眼。管理层提到的经营数据（流量、会员、AI 收入等）正常作为公司"
        "经营情况来陈述即可。\n"
        "5. 涉及财务/经营的具体数字只用我提供的真实数据；**管理层说法与真实数据不一致时以真实"
        "数据为准来写（你是分析师，要写对的）**；不得编造任何数字。\n"
        "6. **结构完整性**：尽量覆盖深度报告核心要素——公司概况、主要产品/服务、"
        "（纪要若提及）管理层、行业格局与竞争、公司竞争优势、成长性、盈利预测与估值、风险提示。"
        "其中公司简介/产品/行业格局/竞争优势可结合公开常识撰写；财务经营的具体数字仍只用真实数据。\n"
        "6.1 **【公司概况】要写得充实**（真实研报的标配开篇，对标官网/招股说明书口径，不能一两句带过）："
        "至少 150–300 字，涵盖——公司成立与发展沿革（关键时间节点/上市情况）、主营业务与核心产品线及其应用领域、"
        "所处产业链位置、主要客户/下游、市场地位、近年经营体量量级。"
        "**优先采用下方提供的【公司公开资料】**（成立/上市日期、主营业务、经营范围、机构简介等权威信息）"
        "结合公开认知写充实；不确定的具体数字宁可定性描述，**不要编造精确数字**。\n"
        "6.2 **【行业分析】要有竞争格局**：写清行业市场结构/集中度/主要玩家及该公司的卡位，"
        "不要只讲行业趋势空话。\n"
        "6.3 **【核心竞争力】单列一节，结合下方【同业对比数据】做横向对比**：用真实数字点出公司"
        "相对同业的强弱（如毛利率/ROE/规模在同业中处于什么位置、领先还是落后、强在哪/短板在哪），"
        "由数据支撑竞争优势判断，而非泛泛罗列『技术领先/品牌优势』。\n"
        "7. **估值**：若提供了 PE/PB/PEG 等估值数据，请写一段估值分析（如当前 PE 处于什么水平、"
        "PEG 是否合理），可做相对估值判断，但不要编造目标价或未提供的预测数字。\n"
        "8. 输出 Markdown：# 报告标题（含核心判断）、## 小标题、- 列点、**加粗**关键词。"
    )
    val_txt = ""
    if valuation:
        val_txt = "\n\n当前估值数据（真实，用于撰写估值部分）：\n" + json.dumps(valuation, ensure_ascii=False)
    # #4：拉巨潮 CNINFO 官方公司资料（招股书/官网口径），用于写充实的"公司概况"
    prof_txt = ""
    try:
        prof = tools.get_company_profile(symbol) or {}
    except Exception:
        prof = {}
    keep = ["公司名称", "所属行业", "成立日期", "上市日期", "官方网站", "主营业务",
            "经营范围", "机构简介", "主营产品", "产品类型", "经营评述"]
    prof_sel = {k: prof[k] for k in keep if prof.get(k)}
    if prof_sel:
        prof_txt = ("\n\n【公司公开资料（来自巨潮 CNINFO 官方披露，撰写「公司概况」请以此为权威依据）】\n"
                    + json.dumps(prof_sel, ensure_ascii=False))
    # #1：抓公司官网首页，补 CNINFO 没有的增量信息（旗下品牌/子公司/业务板块）
    if prof.get("官方网站"):
        try:
            site = tools.fetch_company_site(prof["官方网站"])
        except Exception:
            site = ""
        if site:
            prof_txt += ("\n\n【公司官网首页摘录（增量信息，可据此丰富公司概况——如旗下品牌、"
                         "子公司、业务板块；但只采信明确的事实信息，导航/菜单噪音忽略）】\n" + site[:1800])
    # #3：同业真实财务，撰写「行业分析—竞争格局」和「核心竞争力」时做横向对比
    try:
        peers = _peer_financials(company, symbol, industry)
    except Exception:
        peers = []
    if len(peers) >= 2:
        prof_txt += ("\n\n【同业对比数据（真实，撰写行业竞争格局与核心竞争力时据此横向对比，"
                     "用数字点出公司相对同业的强弱）】\n" + json.dumps(peers, ensure_ascii=False))
    user = (
        f"公司：{company}（{symbol}）\n\n"
        "以下是本次调研提炼出的管理层观点，以及部分观点对应的真实公开财务数据（数据依据），"
        "请据此撰写研报正文：\n"
        + json.dumps(
            [{"观点": v.get("观点"), "真实数据": v.get("数据依据", "")} for v in verdicts],
            ensure_ascii=False, indent=1)
        + prof_txt + val_txt
    )
    resp = _writer.chat.completions.create(
        model=_WRITER_MODEL, temperature=0.5, max_tokens=3000,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return resp.choices[0].message.content.strip()


# —— ⑤ 内联核对批注：把"待核实/数据出入"穿插到正文相关句子后，便于定位；
#    统一用 〔核对：…〕 包裹，可一键正则删除还原干净正文，Word 里渲成灰色 ——
_ANNOT_RE = re.compile(r"〔核对：[^〕]*〕")


def strip_annotations(md: str) -> str:
    """一键删除所有内联核对批注，还原干净正文（供"导出定稿版"用）。"""
    return _ANNOT_RE.sub("", md)


_CONCRETE_SRC = None


def _concrete_sources() -> set:
    """可作为"明确数据源指向"的机构名集合：常用源 + 52篇蒸馏出的具体机构。"""
    names = {"SimilarWeb", "巨潮", "cninfo", "CNINFO", "Wind", "iFinD", "iFind", "同花顺", "Choice",
             "Bloomberg", "彭博", "SMM", "上海有色", "TrendForce", "集邦", "乘联会", "中汽协", "交强险",
             "海关", "统计局", "工信部", "信通院", "GGII", "SNE", "IDC", "Counterpoint", "Omdia",
             "Sensor Tower", "AppsFlyer", "Clarksons", "克拉克森", "QuestMobile", "奥维", "中怡康",
             "弗若斯特", "沙利文", "灼识", "Yole", "Prismark", "Mysteel", "钢联", "中钢协", "QYResearch",
             "尼尔森", "Nielsen", "克而瑞", "中指", "盈蝶", "涌益", "卓创", "百川", "隆众", "SEMI"}
    try:
        pb = json.load(open("datasource_playbook.json", encoding="utf-8")).get("playbook", [])
        for r in pb:
            for m in r.get("指标数据源", []):
                for s in m.get("数据源", []):
                    s = str(s).strip()
                    if len(s) >= 2:
                        names.add(s)
    except Exception:
        pass
    return names


def _has_concrete_source(text: str) -> bool:
    """点评/建议里是否指名了具体第三方数据源（有→保留提醒；只让查年报/公告→视为模糊，丢弃）。"""
    global _CONCRETE_SRC
    if _CONCRETE_SRC is None:
        _CONCRETE_SRC = _concrete_sources()
    t = text or ""
    return any(s in t for s in _CONCRETE_SRC)


def _annotate_inline(body: str, verdicts: list) -> str:
    """让 LLM 把每条"数据出入/待核实"项作为内联批注插到正文相关句子后面。
    批注格式固定 〔核对：⚠️ …〕，不改动其余正文。无可标注项则原样返回。"""
    diverge = [v for v in verdicts if v.get("结论") in _DIVERGE]
    # 只对"知道该去哪查"的『数据不足待补充』提示；"一手无法核验"(未披露/彻底无源，如腾讯那种)
    # 不再批注，避免像之前每条经营观点都挂一串"建议核实"的过度提示。
    pending = [v for v in verdicts if v.get("结论") == "数据不足待补充"]
    flags = []
    for v in diverge:
        flags.append({"观点": v.get("观点", ""),
                      "批注": f"⚠️ 管理层称『{v.get('观点','')}』，但据公开数据{v.get('数据依据','')}；"
                              f"建议①采信管理层②采信数据③另寻渠道核实"})
    for v in pending:
        src = v.get("点评", "")
        # 只保留指名了具体数据源的提醒；模糊的(查年报/公告/渠道调研/第三方数据)直接丢弃
        if not _has_concrete_source(src):
            continue
        flags.append({"观点": v.get("观点", ""),
                      "批注": f"⚠️ 『{v.get('观点','')}』公开财报无对应数据，{src}"})
    if not flags:
        return body
    system = (
        "你是研报编辑。下面给你一篇【干净的研报正文】(markdown) 和一组【核对批注】。"
        "请把每条批注作为【内联批注】插入到正文中**讨论该观点的那句话/那段之后**，格式严格为："
        "〔核对：批注内容〕（用全角〔〕包裹，紧跟相关句子，同段内即可）。\n"
        "规则：\n"
        "1. **只插入批注，绝不改动、删减、改写正文任何其它文字**；\n"
        "2. 每条批注插在与其『观点』最相关的位置；正文若没明显对应句，就插到最相关的小节末尾；\n"
        "3. 一条批注只出现一次；\n"
        "4. 直接输出插好批注后的完整 markdown，不要解释。"
    )
    user = ("【研报正文】\n" + body + "\n\n【核对批注】\n" +
            json.dumps(flags, ensure_ascii=False, indent=1))
    try:
        resp = _writer.chat.completions.create(
            model=_WRITER_MODEL, temperature=0.2, max_tokens=4000,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        out = resp.choices[0].message.content.strip()
        # 兜底：模型若漏插了某条，把漏的补到文末，保证不丢核对信息
        for f in flags:
            mark = f"〔核对：{f['批注']}〕"
            if f["批注"][:12] not in out:
                out += f"\n\n{mark}"
        return out
    except Exception:
        # LLM 失败则退化为：正文 + 文末批注清单（信息不丢）
        tail = "\n\n" + "\n".join(f"〔核对：{f['批注']}〕" for f in flags)
        return body + tail


def revise(current_md: str, feedback: str, company: str, symbol: str,
           industry: str = "") -> str:
    """③ 对话式修订：按用户反馈【只重写相关段落】，其余原样保留，返回完整研报 markdown。"""
    system = (
        "你是资深券商分析师，正在根据用户反馈修订一篇已成稿的【调研点评】研报。\n"
        "规则：\n"
        "1. **只修改与用户要求相关的段落/小节，其余内容一字不动**；\n"
        "2. 保持研报专业写法与原结构；小标题要具体、不空泛；\n"
        "3. **严禁元话术**（核验/无法核验/待核实等不进正文）；\n"
        "4. **不得编造任何财务/经营数字**，只能沿用正文已有的真实数字；\n"
        "5. 正文里形如 〔核对：…〕 的灰色内联批注请【原样保留】，不要删改；\n"
        "6. 直接输出修订后的【完整研报 markdown】，不要解释、不要加说明。"
    )
    user = (f"公司：{company}（{symbol}）" + (f" · {industry}" if industry else "") +
            f"\n\n【当前研报全文】\n{current_md}\n\n【用户修改要求】\n{feedback}")
    resp = _writer.chat.completions.create(
        model=_WRITER_MODEL, temperature=0.4, max_tokens=4000,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return resp.choices[0].message.content.strip()


def revise_batch(current_md: str, edits: list, company: str = "", symbol: str = "",
                 industry: str = "") -> str:
    """③/阅读器：批量内联修订。edits=[{"selected":选中原文,"comment":批注/要求}, ...]，
    针对每条选中文本按批注重写【该句/该段】，其余原样保留，返回完整研报 markdown。"""
    edits = [e for e in (edits or []) if e.get("comment")]
    if not edits:
        return current_md
    system = (
        "你是资深券商分析师，正在根据用户在研报上做的【多条批注】批量修订一篇已成稿的研报。\n"
        "每条批注含『选中原文』和『修改要求』。规则：\n"
        "1. 对每条批注，**只修改它选中的那句/那段，按要求改写**，与批注无关的内容一字不动；\n"
        "2. 若多条批注涉及同一处，综合处理；保持研报专业写法与原结构；\n"
        "3. **严禁元话术**（核验/无法核验/待核实等不进正文）；**不得编造任何数字**，只沿用正文已有真实数字；\n"
        "4. 正文里形如 〔核对：…〕 的灰色内联批注请【原样保留】；\n"
        "5. 直接输出修订后的【完整研报 markdown】，不要解释、不要附修改说明。"
    )
    user = (f"公司：{company}（{symbol}）" + (f" · {industry}" if industry else "") +
            f"\n\n【当前研报全文】\n{current_md}\n\n【用户的批注（逐条修改要求）】\n" +
            json.dumps(edits, ensure_ascii=False, indent=1))
    resp = _writer.chat.completions.create(
        model=_WRITER_MODEL, temperature=0.4, max_tokens=4000,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return resp.choices[0].message.content.strip()


# —— Markdown → Word ——
def _set_cn(run, size=11, bold=False, color=None):
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def _add_bold_split(p, text, size=11, color=None):
    for i, seg in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if seg:
            _set_cn(p.add_run(seg), size, bold=(i % 2 == 1), color=color)


def _add_inline(p, text, size=11, color=None):
    """渲染一行：普通文字按 **加粗** 处理；内联批注〔核对：…〕渲成灰色小字。"""
    pos = 0
    for m in _ANNOT_RE.finditer(text):
        if m.start() > pos:
            _add_bold_split(p, text[pos:m.start()], size, color)
        _set_cn(p.add_run(m.group()), size - 0.5, color=_GREY)
        pos = m.end()
    if pos < len(text):
        _add_bold_split(p, text[pos:], size, color)


# 哪些小标题算"财务/盈利节" → 图表内联嵌在它之后（对标真实研报：图随文走）
_FIN_HEAD_RE = re.compile(r"(财务|盈利|业绩|利润|营收|营业收入|毛利|净利|经营情况|财报|估值)")


_EVID_CAP = {}   # 经营指标交叉验证图的 路径 → 图题（每次生成时刷新）


def _chart_caption(path: str) -> str:
    if path in _EVID_CAP:
        return _EVID_CAP[path]
    base = os.path.basename(path)
    for suf, cap in (("_rev.png", "营业收入及同比"), ("_profit.png", "归母净利润及同比"),
                     ("_margin.png", "毛利率与净利率"), ("_roe.png", "ROE 与资产负债率")):
        if base.endswith(suf):
            return cap
    return "财务数据趋势"


# —— 按章节摆图：每类图该贴哪个章节（公司概况/行业/财务）——
_CHART_SECTION = [
    ("公司", re.compile(r"公司(概况|简介|概览|介绍)|发展历程|股权")),
    ("行业", re.compile(r"行业|市场格局|竞争格局|赛道|产业链|同业")),
    ("财务", re.compile(r"财务|盈利|业绩|利润|营收|毛利|净利|估值|经营")),
]


def _chart_group(path: str) -> str:
    b = os.path.basename(path)
    if b.endswith(("_timeline.png", "_equity.png")):
        return "公司"
    if b.endswith(("_chain.png", "_peer.png")):
        return "行业"
    return "财务"


def plan_chart_placement(lines: list, chart_paths: list) -> dict:
    """算每组图插在哪一行(下一个 ## 之前)。返回 {插入行索引: [路径...]}。
    公司类→公司概况节后、行业类→行业节后、财务类→财务节后；找不到对应节就落文末。"""
    groups = {}
    for p in chart_paths or []:
        groups.setdefault(_chart_group(p), []).append(p)
    sec_rx = dict(_CHART_SECTION)
    plan = {}
    for key in ("公司", "行业", "财务"):   # 固定顺序，保证图号自上而下
        paths = groups.get(key)
        if not paths:
            continue
        rx = sec_rx[key]
        h = next((i for i, l in enumerate(lines) if l.startswith("## ") and rx.search(l)), None)
        if h is None:
            idx = len(lines)
        else:
            idx = next((j for j in range(h + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
        plan.setdefault(idx, []).extend(paths)
    return plan


def build_peer_comparison(company: str, symbol: str, industry: str = "") -> list:
    """同业对比图（#2）：本公司 + 可比公司 最新年度营收(柱)与毛利率(线)。返回路径并登记图题。"""
    import os
    import chart_maker
    targets = [{"name": company, "symbol": symbol}] + _suggest_comps(company, symbol, industry)
    names, revs, margins = [], [], []
    for t in targets[:5]:
        rev = _annual_series(t["symbol"], "营业总收入")
        if not rev:
            continue
        gm = _annual_series(t["symbol"], "毛利率")
        latest = max(rev)
        names.append(str(t["name"])[:6]); revs.append(rev[latest]); margins.append(gm.get(latest))
    if len(names) < 2:
        return []
    p = os.path.join("charts", f"{symbol}_peer.png")
    try:
        chart_maker.make_peer_chart(p, f"{industry or '同业'}对比（营收与毛利率）", names, revs, margins)
    except Exception:
        return []
    _EVID_CAP[p] = "同业对比（营收与毛利率）"
    return [p]


def build_evidence_charts(symbol: str, verdicts: list) -> list:
    """#1：核验时若外部数据源取到了某经营指标的多期序列(verdict['证据'])，画成交叉验证图。
    返回新增的图表路径（追加到报告图表里，一行两个展示）；同时登记图题。"""
    import chart_maker
    paths = []
    for i, v in enumerate(verdicts):
        ev = v.get("证据") or {}
        pts = ev.get("points") or []
        if len(pts) < 2:
            continue
        label = ev.get("指标", "经营指标")
        source = ev.get("来源", "第三方")
        try:
            p = chart_maker.make_evidence_chart(symbol, i, label, pts, source)
        except Exception:
            continue
        _EVID_CAP[p] = f"{label}（{source}）"
        paths.append(p)
    return paths


def _emit_charts(doc, chart_paths, start=1):
    """图表【一行两个】嵌入（对标真实研报）：每格 图题(上) + 图 + 资料来源(下)。"""
    for k in range(0, len(chart_paths), 2):
        pair = chart_paths[k:k + 2]
        table = doc.add_table(rows=1, cols=len(pair))
        for j, cp in enumerate(pair):
            cell = table.rows[0].cells[j]
            capp = cell.paragraphs[0]; capp.alignment = 1
            capp.paragraph_format.space_before = Pt(6)
            _set_cn(capp.add_run(f"图{start + k + j}：{_chart_caption(cp)}"), 9, bold=True, color=_NAVY)
            imgp = cell.add_paragraph(); imgp.alignment = 1
            try:
                imgp.add_run().add_picture(cp, width=Inches(2.9))
            except Exception:
                pass
            srcp = cell.add_paragraph(); srcp.alignment = 1
            _set_cn(srcp.add_run("资料来源：公司财报、akshare"), 7.5, color=_GREY)


def _render_md_table(doc, rows):
    """把 markdown 表格行渲成 Word 表（首行表头蓝色加粗，去掉 |---| 分隔行）。"""
    parsed = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    parsed = [c for c in parsed if not all((x and set(x) <= set("-: ")) for x in c)]
    if not parsed:
        return
    ncol = max(len(r) for r in parsed)
    table = doc.add_table(rows=0, cols=ncol)
    try:
        table.style = "Light Grid Accent 1"
    except Exception:
        pass
    for i, r in enumerate(parsed):
        wc = table.add_row().cells
        for j in range(ncol):
            _set_cn(wc[j].paragraphs[0].add_run(r[j] if j < len(r) else ""),
                    9.5, bold=(i == 0), color=(_NAVY if i == 0 else None))


def md_to_docx(md: str, company: str, symbol: str, chart_paths: list = None) -> bytes:
    doc = Document()
    doc.styles["Normal"].font.name = "Microsoft YaHei"
    doc.styles["Normal"].element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    chart_paths = chart_paths or []
    lines = md.splitlines()
    inserts = plan_chart_placement(lines, chart_paths)   # {行索引: [图路径]} 按章节摆
    fig_no = [1]
    tbl_buf = []

    def _flush_table():
        if tbl_buf:
            try:
                _render_md_table(doc, list(tbl_buf))
            except Exception:
                pass
            tbl_buf.clear()

    for i, raw in enumerate(lines):
        if i in inserts:                 # 该章节末尾，嵌入对应组的图
            _flush_table()
            _emit_charts(doc, inserts[i], start=fig_no[0]); fig_no[0] += len(inserts[i])
        line = raw.rstrip()
        # markdown 表格行先缓冲，遇到非表格行再整体渲成 Word 表
        if line.lstrip().startswith("|") and line.count("|") >= 2:
            tbl_buf.append(line.strip())
            continue
        _flush_table()
        if not line.strip():
            continue
        if line.startswith("# "):
            p = doc.add_paragraph(); p.alignment = 1
            _set_cn(p.add_run(line[2:].strip()), 18, bold=True, color=_NAVY)
        elif line.startswith("## "):
            p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(10)
            _set_cn(p.add_run(line[3:].strip()), 13.5, bold=True, color=_NAVY)
        elif line.startswith("### "):
            p = doc.add_paragraph()
            _set_cn(p.add_run(line[4:].strip()), 12, bold=True)
        elif line.strip() == "---":
            continue
        elif line.lstrip().startswith(("- ", "• ", "* ")):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.line_spacing = 1.35
            _add_inline(p, line.lstrip()[2:].strip())
        else:
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = 1.5
            _add_inline(p, line.strip())

    _flush_table()
    if len(lines) in inserts:          # 文末兜底组（没匹配到章节的图）
        _emit_charts(doc, inserts[len(lines)], start=fig_no[0])

    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(14)
    _set_cn(p.add_run("免责声明：本报告为 AI 基于调研纪要与公开数据生成的研报初稿，仅供分析师参考，"
                      "不构成投资建议，最终以分析师复核定稿为准。"), 8.5, color=_GREY)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# —— 真实数据表（财务摘要 + 可比公司估值），对标真实研报的表格形式 ——
def _annual_series(symbol: str, metric: str) -> dict:
    """某指标最近年度(1231)值 → {年份: 值}。失败返回 {}。"""
    try:
        d = tools.get_financial_metric(metric, symbol, periods=24) or {}
    except Exception:
        return {}
    out = {}
    for r in d.get("数据_由近到远", []):
        p = str(r.get("报告期", "")).replace("-", "")
        if len(p) >= 8 and p[4:8] == "1231" and r.get("值") is not None:
            out[p[:4]] = r["值"]
    return out


def _financial_summary_md(symbol: str) -> str:
    """核心财务数据表（多年份 + 同比，真实历史值；对标真实研报盈利摘要表）。"""
    rev = _annual_series(symbol, "营业总收入")
    prof = _annual_series(symbol, "归母净利润")
    gm = _annual_series(symbol, "毛利率")
    nm = _annual_series(symbol, "销售净利率")
    roe = _annual_series(symbol, "净资产收益率(ROE)")
    eps = _annual_series(symbol, "基本每股收益")
    years = sorted({*rev, *prof})[-4:]
    if len(years) < 2:
        return ""

    def fmt(d, y, dec):
        v = d.get(y)
        return f"{v:.{dec}f}" if v is not None else "-"

    def yoy(d):
        cells = []
        for i, y in enumerate(years):
            py = years[i - 1] if i else None
            if i and py in d and d.get(py) not in (0, None) and y in d:
                cells.append(f"{(d[y] / d[py] - 1) * 100:.1f}%")
            else:
                cells.append("-")
        return cells

    rows = ["| 财务摘要 | " + " | ".join(years) + " |", "|" + "---|" * (len(years) + 1),
            "| 营业收入(亿元) | " + " | ".join(fmt(rev, y, 1) for y in years) + " |",
            "| 　同比 | " + " | ".join(yoy(rev)) + " |",
            "| 归母净利润(亿元) | " + " | ".join(fmt(prof, y, 2) for y in years) + " |",
            "| 　同比 | " + " | ".join(yoy(prof)) + " |",
            "| 毛利率(%) | " + " | ".join(fmt(gm, y, 1) for y in years) + " |",
            "| 销售净利率(%) | " + " | ".join(fmt(nm, y, 1) for y in years) + " |",
            "| ROE(%) | " + " | ".join(fmt(roe, y, 1) for y in years) + " |"]
    if any(eps.get(y) is not None for y in years):
        rows.append("| 每股收益(元) | " + " | ".join(fmt(eps, y, 2) for y in years) + " |")
    return "## 核心财务数据\n\n" + "\n".join(rows) + "\n"


@lru_cache(maxsize=64)
def _suggest_comps(company: str, symbol: str, industry: str) -> list:
    """LLM 建议 3-4 家可比上市公司（名称+代码）；估值/同业对比/竞争格局共用，结果缓存避免重复调。"""
    try:
        r = _client.chat.completions.create(
            model=_MODEL, temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "你是券商分析师，给目标公司列可比A股/港股上市公司。只输出JSON。"},
                      {"role": "user", "content": f"目标：{company}（{symbol}），行业：{industry or '未知'}。"
                       "输出 {\"comps\":[{\"name\":\"简称\",\"symbol\":\"A股6位/港股5位\"}]}，3-4家，不含目标本身。"}])
        out = []
        for c in json.loads(r.choices[0].message.content).get("comps", [])[:4]:
            sym = re.sub(r"\D", "", str(c.get("symbol", "")))
            if sym:
                out.append({"name": str(c.get("name", "")).strip(), "symbol": sym})
        return out
    except Exception:
        return []


def _peer_financials(company: str, symbol: str, industry: str) -> list:
    """本公司 + 可比公司 最新年度 营收/毛利率/ROE（真实），供"竞争格局/核心竞争力"横向对比。"""
    rows = []
    for t in ([{"name": company, "symbol": symbol}] + list(_suggest_comps(company, symbol, industry)))[:5]:
        rev = _annual_series(t["symbol"], "营业总收入")
        if not rev:
            continue
        latest = max(rev)
        gm = _annual_series(t["symbol"], "毛利率")
        roe = _annual_series(t["symbol"], "净资产收益率(ROE)")
        rows.append({"公司": t["name"], "营收(亿元)": rev[latest],
                     "毛利率(%)": gm.get(latest), "ROE(%)": roe.get(latest)})
    return rows


def _valuation_md(company: str, symbol: str, industry: str) -> str:
    """可比公司估值表（PE/PB/总市值，全真实取数）。全拿不到则返回空。"""
    targets = [{"name": f"{company}（本公司）", "symbol": symbol}] + _suggest_comps(company, symbol, industry)
    rows, got = ["| 公司 | 代码 | PE(TTM) | PB | 总市值(亿元) |", "|---|---|---|---|---|"], 0
    for d in targets:
        try:
            v = tools.get_valuation(d["symbol"]) or {}
        except Exception:
            v = {}
        pe, pb, mc = v.get("PE_TTM"), v.get("PB"), v.get("总市值亿元")
        if pe is not None or pb is not None:
            got += 1
        rows.append(f"| {d['name']} | {d['symbol']} | {pe if pe is not None else '-'} | "
                    f"{pb if pb is not None else '-'} | {mc if mc is not None else '-'} |")
    if got == 0:
        return ""
    return ("## 可比公司估值\n\n" + "\n".join(rows) +
            "\n\n*资料来源：akshare 实时估值；可比公司由模型建议、请分析师复核口径。*\n")


def _insert_tables(body: str, company: str, symbol: str, industry: str) -> str:
    """核心财务数据表插到主标题后；可比估值表插到第一个"风险"小节前（无则文末）。"""
    lines = body.splitlines()
    val = _valuation_md(company, symbol, industry)
    if val:
        risk_i = next((i for i, l in enumerate(lines) if l.startswith("## ") and "风险" in l), len(lines))
        lines = lines[:risk_i] + [val, ""] + lines[risk_i:]
    fin = _financial_summary_md(symbol)
    if fin:
        h1 = next((i for i, l in enumerate(lines) if l.startswith("# ")), -1)
        ins = h1 + 1 if h1 >= 0 else 0
        lines = lines[:ins] + ["", fin] + lines[ins:]
    return "\n".join(lines)


# —— 结构示意图（发展历程/股权结构/产业链），从结构化信息画，非财务序列 ——
def _extract_milestones(company: str, text: str) -> list:
    if not text:
        return []
    try:
        r = _client.chat.completions.create(
            model=_MODEL, temperature=0.2, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "从公司资料里提取发展历程关键里程碑(成立/转型/关键产品/上市/重大事件)。只输出JSON。"},
                      {"role": "user", "content": f"公司：{company}\n资料：{text[:2500]}\n"
                       "输出 {\"milestones\":[{\"year\":\"2011\",\"event\":\"≤14字\"}]}，按年份升序，4-7个。"}])
        ms = json.loads(r.choices[0].message.content).get("milestones", [])
        return [{"year": str(m.get("year", "")).strip()[:4], "event": str(m.get("event", "")).strip()}
                for m in ms if m.get("year") and m.get("event")]
    except Exception:
        return []


def _industry_chain(company: str, industry: str) -> list:
    try:
        r = _client.chat.completions.create(
            model=_MODEL, temperature=0.3, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "给出某行业产业链格局(上中下游及各环节代表企业/环节)。只输出JSON。"},
                      {"role": "user", "content": f"{company} 所属【{industry}】行业。输出 "
                       "{\"stages\":[{\"name\":\"上游：XX\",\"items\":[\"..\",\"..\"]}]}，"
                       "3-4个环节，每环节2-4条，条目≤8字。"}])
        return json.loads(r.choices[0].message.content).get("stages", [])
    except Exception:
        return []


def build_structure_diagrams(company: str, symbol: str, industry: str = "") -> list:
    """画 发展历程/股权结构/产业链 三类结构图（数据来自 LLM 提炼 + akshare 股东）。返回路径并登记图题。"""
    import os
    import diagram_maker
    paths = []
    try:
        prof = tools.get_company_profile(symbol) or {}
    except Exception:
        prof = {}
    text = ""
    if prof.get("成立日期"):
        text += f"成立{prof['成立日期']}；上市{prof.get('上市日期', '')}。"
    text += " ".join(str(prof.get(k, "")) for k in ("机构简介", "经营范围", "主营业务"))
    if prof.get("官方网站"):
        try:
            text += " " + tools.fetch_company_site(prof["官方网站"])
        except Exception:
            pass
    # ① 发展历程
    ms = _extract_milestones(company, text)
    if len(ms) >= 2:
        p = os.path.join("charts", f"{symbol}_timeline.png")
        if diagram_maker.timeline_diagram(p, company, ms):
            _EVID_CAP[p] = f"{company}发展历程"; paths.append(p)
    # ② 股权结构
    try:
        holders = tools.get_top_holders(symbol)
    except Exception:
        holders = []
    if holders:
        p = os.path.join("charts", f"{symbol}_equity.png")
        if diagram_maker.equity_diagram(p, company, holders):
            _EVID_CAP[p] = f"{company}股权结构"; paths.append(p)
    # ③ 产业链格局
    if industry:
        stages = _industry_chain(company, industry)
        if len(stages) >= 2:
            p = os.path.join("charts", f"{symbol}_chain.png")
            if diagram_maker.chain_diagram(p, f"{industry}行业产业链格局", stages):
                _EVID_CAP[p] = f"{industry}行业产业链格局"; paths.append(p)
    return paths


def build_markdown(company: str, symbol: str, verdicts: list, industry: str = "",
                   valuation: dict = None) -> str:
    """研报正文（干净专业）+ 内联核对批注 + 真实数据表（财务摘要/可比估值）。"""
    body = _compose_body(company, symbol, verdicts, industry, valuation)
    body = _annotate_inline(body, verdicts)
    return _insert_tables(body, company, symbol, industry)


def build_docx(company: str, symbol: str, verdicts: list, industry: str = "",
               valuation: dict = None, chart_paths: list = None) -> bytes:
    md = build_markdown(company, symbol, verdicts, industry, valuation)
    return md_to_docx(md, company, symbol, chart_paths)
