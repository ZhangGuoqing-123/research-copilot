# -*- coding: utf-8 -*-
"""数据源插件中心（④用户自定义数据源）。

核心思想：每个数据源是一个"插件"，声明①接入方式（内置免费/填API key/需本机客户端）
②凭证字段③它给 agent 增加哪些取数工具。用户在前端开关 + 填凭证后，
`build_toolset(config)` 据此**动态拼出 agent 本次可用的工具集**，agent.py 不写死工具。

接入方式现实差异（已对用户交底）：
- builtin   ：内置免费（akshare），永远可用；
- api_key   ：填 key/token 即用的 Web API（Tushare、SimilarWeb…）——真·即插即用；
- local_client：Wind/iFinD/Choice/Bloomberg，需在本机装客户端+登录+账号开通API权限，
               云端 demo 点不亮，这里做成"已登记·探测客户端"的优雅占位。
"""
import importlib
import json

import tools  # 内置 akshare 工具


# ========== 各数据源的"工具构造器"：给定凭证 → 返回 (tool_specs, tool_funcs) ==========
def _akshare_tools(_creds):
    """内置免费：A股/港股财务指标 + A股估值。"""
    specs = [
        {"type": "function", "function": {
            "name": "get_financial_metric",
            "description": "拉取某公司某财务指标最近N期真实数据（公开财报/akshare，免费）。营收/利润/毛利率/净利率/ROE/增长率/负债率等。",
            "parameters": {"type": "object", "properties": {
                "metric": {"type": "string", "description": "指标名，如 营业总收入/毛利率/销售净利率/净资产收益率(ROE)/营业总收入增长率/资产负债率"},
                "symbol": {"type": "string", "description": "股票代码"},
                "periods": {"type": "integer", "description": "取最近几期，默认8"}},
                "required": ["metric"]}}},
        {"type": "function", "function": {
            "name": "get_valuation",
            "description": "拉取公司当前估值（A股：PE_TTM/PE静/PB/PEG/总市值，akshare免费）。涉及贵不贵/估值/PE类观点用。港股暂不支持。",
            "parameters": {"type": "object", "properties": {
                "symbol": {"type": "string", "description": "股票代码"}}}}},
    ]
    return specs, {"get_financial_metric": tools.get_financial_metric,
                   "get_valuation": tools.get_valuation}


def _tushare_tools(creds):
    """Tushare Pro（填免费 token 即用）：财务指标 fina_indicator（ROE/毛利率/净利率等，季度）。"""
    token = (creds or {}).get("token", "").strip()
    if not token:
        return [], {}
    try:
        ts = importlib.import_module("tushare")
    except Exception:
        return [], {}
    pro = ts.pro_api(token)

    def get_tushare_fina_indicator(symbol: str, periods: int = 8, **_):
        """Tushare 财务指标：ROE/毛利率/净利率/EPS 等（季度，近 periods 期）。"""
        ts_code = _to_ts_code(symbol)
        if not ts_code:
            return {"error": f"无法识别为可查的 A 股代码：{symbol}"}
        try:
            df = pro.fina_indicator(ts_code=ts_code,
                                    fields="end_date,roe,grossprofit_margin,netprofit_margin,eps,or_yoy")
            df = df.sort_values("end_date", ascending=False).head(periods)
            rows = [{"报告期": r["end_date"], "ROE": r.get("roe"),
                     "毛利率": r.get("grossprofit_margin"), "净利率": r.get("netprofit_margin"),
                     "EPS": r.get("eps"), "营收同比": r.get("or_yoy")} for _, r in df.iterrows()]
            return {"来源": "Tushare", "ts_code": ts_code, "数据_由近到远": rows}
        except Exception as e:
            return {"error": f"Tushare 取数失败：{repr(e)[:120]}"}

    spec = {"type": "function", "function": {
        "name": "get_tushare_fina_indicator",
        "description": "用 Tushare 拉财务指标(ROE/毛利率/净利率/EPS/营收同比，季度)，可与 akshare 交叉印证。",
        "parameters": {"type": "object", "properties": {
            "symbol": {"type": "string", "description": "股票代码(A股6位)"},
            "periods": {"type": "integer", "description": "取最近几期，默认8"}},
            "required": ["symbol"]}}}
    return [spec], {"get_tushare_fina_indicator": get_tushare_fina_indicator}


def _similarweb_tools(creds):
    """SimilarWeb（填付费 API key 即用）：网站访问量/流量，核验传媒/电商/平台类经营观点。"""
    key = (creds or {}).get("api_key", "").strip()
    if not key:
        return [], {}

    def get_website_visits(domain: str, **_):
        """SimilarWeb 网站近月总访问量。domain 如 focuschina.com。"""
        try:
            import urllib.request
            url = (f"https://api.similarweb.com/v1/website/{domain}/total-traffic-and-engagement/"
                   f"visits?api_key={key}&granularity=monthly&main_domain_only=true&format=json")
            with urllib.request.urlopen(url, timeout=20) as r:
                data = json.load(r)
            return {"来源": "SimilarWeb", "domain": domain, "visits": data.get("visits")}
        except Exception as e:
            return {"error": f"SimilarWeb 取数失败：{repr(e)[:120]}"}

    spec = {"type": "function", "function": {
        "name": "get_website_visits",
        "description": "用 SimilarWeb 查网站月访问量/流量，核验传媒/电商/平台类的用户量、流量类观点。",
        "parameters": {"type": "object", "properties": {
            "domain": {"type": "string", "description": "网站主域名，如 focuschina.com"}},
            "required": ["domain"]}}}
    return [spec], {"get_website_visits": get_website_visits}


def _local_client_probe(module_name):
    """Wind/iFinD/Choice/Bloomberg：探测本机是否装了对应 Python 客户端库。"""
    def _builder(_creds):
        try:
            importlib.import_module(module_name)
        except Exception:
            return [], {}     # 没装客户端 → 不提供工具（前端会显示"需本机客户端"）
        # 装了也仅占位：真正取数需登录+API权限，按需在此实现具体工具
        return [], {}
    return _builder


def _to_ts_code(symbol: str) -> str:
    """6 位 A 股代码 → Tushare 的 ts_code（600000.SH / 000001.SZ / 300xxx.SZ）。非 A 股返回空。"""
    import re
    d = re.sub(r"\D", "", symbol or "")
    if len(d) != 6:
        return ""
    return d + (".SH" if d[0] == "6" else ".SZ")


# ========== 数据源登记表（前端据此渲染"数据源中心"） ==========
SOURCES = [
    {"id": "akshare", "名称": "akshare（内置免费）", "接入方式": "builtin", "可得性": "免费",
     "凭证字段": [], "默认开": True, "说明": "公开财报与估值，开箱即用。",
     "_builder": _akshare_tools},
    {"id": "tushare", "名称": "Tushare Pro", "接入方式": "api_key", "可得性": "注册免费",
     "凭证字段": [{"key": "token", "label": "Tushare token", "help": "tushare.pro 注册后在『个人主页-接口TOKEN』复制"}],
     "默认开": False, "说明": "财务指标(ROE/毛利率/净利率/EPS)，可与 akshare 交叉印证。",
     "_builder": _tushare_tools},
    {"id": "similarweb", "名称": "SimilarWeb", "接入方式": "api_key", "可得性": "付费",
     "凭证字段": [{"key": "api_key", "label": "SimilarWeb API key", "help": "用于查网站访问量/流量"}],
     "默认开": False, "说明": "网站访问量/流量，核验传媒·电商·平台类经营观点。",
     "_builder": _similarweb_tools},
    {"id": "wind", "名称": "Wind（WindPy）", "接入方式": "local_client", "可得性": "需本机客户端+API权限",
     "凭证字段": [], "默认开": False,
     "说明": "需本机装 Wind 终端并登录、账号开通数据API权限；云端不可用。",
     "_builder": _local_client_probe("WindPy")},
    {"id": "ifind", "名称": "同花顺 iFinD", "接入方式": "local_client", "可得性": "需本机客户端+API权限",
     "凭证字段": [], "默认开": False,
     "说明": "需本机装 iFinD 并登录、账号开通API权限；云端不可用。",
     "_builder": _local_client_probe("iFinDPy")},
    {"id": "choice", "名称": "东方财富 Choice", "接入方式": "local_client", "可得性": "需本机客户端+API权限",
     "凭证字段": [], "默认开": False,
     "说明": "需本机装 Choice 并登录、账号开通API权限；云端不可用。",
     "_builder": _local_client_probe("EmQuantAPI")},
    {"id": "bloomberg", "名称": "Bloomberg", "接入方式": "local_client", "可得性": "需终端/BPIPE",
     "凭证字段": [], "默认开": False,
     "说明": "需本机运行 Bloomberg 终端(blpapi)；云端不可用。",
     "_builder": _local_client_probe("blpapi")},
]
_BY_ID = {s["id"]: s for s in SOURCES}


# ========== 用户自定义数据源（"自行添加"）：持久化定义 + 通用 REST 取数工具 ==========
import os
import re as _re

USER_FILE = "user_sources.json"


def load_user_sources() -> list:
    """读用户自行添加的数据源定义（只存定义，不存 key；key 运行时从前端配置传入）。"""
    if not os.path.exists(USER_FILE):
        return []
    try:
        return json.load(open(USER_FILE, encoding="utf-8")).get("sources", [])
    except Exception:
        return []


def _save_user_sources(items: list):
    json.dump({"sources": items}, open(USER_FILE, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)


def add_user_source(名称: str, 说明: str, endpoint: str = "", 需要key: bool = True) -> dict:
    """新增一个自定义数据源。endpoint 是 URL 模板，可含 {query} 和 {key} 占位符。
    说明=告诉 agent 这个源给什么数据/适合核验什么（会作为工具描述，决定 agent 何时调它）。"""
    items = load_user_sources()
    slug = _re.sub(r"[^a-z0-9]+", "", (名称 or "").lower())[:16]
    base = ("u_" + slug) if slug else "u_src"
    sid, n = base, 1
    existing = {s["id"] for s in items}
    while sid in existing:
        n += 1; sid = f"{base}{n}"
    src = {"id": sid, "名称": 名称.strip() or sid, "说明": (说明 or "").strip(),
           "endpoint": (endpoint or "").strip(), "需要key": bool(需要key)}
    items.append(src); _save_user_sources(items)
    return src


def remove_user_source(sid: str):
    _save_user_sources([s for s in load_user_sources() if s.get("id") != sid])


def _make_custom_builder(src: dict):
    """给一个自定义源生成"工具构造器"：通用 HTTP GET，把 {query}/{key} 填进 endpoint。"""
    def _builder(creds):
        endpoint = (src.get("endpoint") or "").strip()
        if not endpoint:
            return [], {}
        key = (creds or {}).get("api_key", "").strip()
        if src.get("需要key") and not key:
            return [], {}                       # 需要 key 但没填 → 不接通

        def _query(query: str = "", **_):
            try:
                import urllib.parse
                import urllib.request
                url = (endpoint.replace("{query}", urllib.parse.quote(str(query)))
                               .replace("{key}", urllib.parse.quote(key)))
                req = urllib.request.Request(url, headers={"User-Agent": "research-agent/1.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read().decode("utf-8", "ignore")[:4000]
                try:
                    return {"来源": src["名称"], "data": json.loads(raw)}
                except Exception:
                    return {"来源": src["名称"], "text": raw}
            except Exception as e:
                return {"error": f"{src['名称']} 取数失败：{repr(e)[:120]}"}

        name = "query_" + src["id"]
        spec = {"type": "function", "function": {
            "name": name,
            "description": ((src.get("说明") or src["名称"])[:280] + "（用户自定义数据源）"),
            "parameters": {"type": "object", "properties": {
                "query": {"type": "string", "description": "查询关键词/参数，替换 endpoint 里的 {query}"}},
                "required": ["query"]}}}
        return [spec], {name: _query}
    return _builder


def _all_sources():
    """内置 + 用户自定义，统一带 _builder 与 自定义 标记，供 list/build 共用。"""
    out = list(SOURCES)
    for u in load_user_sources():
        out.append({**u, "接入方式": "custom_api",
                    "可得性": "自定义", "默认开": False, "自定义": True,
                    "凭证字段": ([{"key": "api_key", "label": f"{u['名称']} API key",
                                  "help": "若该接口需要鉴权，在此填入"}] if u.get("需要key") else []),
                    "_builder": _make_custom_builder(u)})
    return out


def list_sources():
    """给前端的数据源元信息（内置 + 用户自定义；不含内部 _builder）。"""
    return [{k: v for k, v in s.items() if not k.startswith("_")} for s in _all_sources()]


def build_toolset(config: dict = None):
    """根据用户配置拼出本次 agent 可用的 (tool_specs, tool_funcs)。
    config: {source_id: {"enabled": bool, "credentials": {...}}}。akshare 恒开。
    内置源 + 用户自定义源统一处理。返回还附带一份"已启用源"清单供 UI/提示词用。"""
    config = config or {}
    specs, funcs, enabled = [], {}, []
    for s in _all_sources():
        cfg = config.get(s["id"], {})
        on = s.get("默认开", False) if "enabled" not in cfg else cfg.get("enabled")
        if s["id"] == "akshare":
            on = True   # 内置免费恒开
        if not on:
            continue
        sp, fn = s["_builder"](cfg.get("credentials", {}))
        if fn:                       # 有真实可用工具才算"接通"
            specs.extend(sp); funcs.update(fn); enabled.append(s["名称"])
    return specs, funcs, enabled
