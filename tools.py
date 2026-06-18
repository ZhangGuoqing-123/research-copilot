# -*- coding: utf-8 -*-
"""数据工具层：agent 可调用的"硬数据"工具。

设计成可插拔：当前用免费的 akshare 实现；将来接 Wind/iFind 只需在这里
新增/替换实现，agent 的核验循环（agent.py）完全不用改。
"""
import re
import warnings

import akshare as ak

warnings.filterwarnings("ignore")

# 金额型指标（akshare 单位为元）→ 转亿元便于阅读；其余按原始口径（百分比/比率/天数）返回
_AMOUNT_METRICS = {
    "归母净利润", "营业总收入", "营业成本", "净利润", "扣非净利润",
    "股东权益合计(净资产)", "经营现金流量净额", "商誉",
}
_abstract_cache = {}


def _get_abstract(symbol: str):
    if symbol not in _abstract_cache:
        _abstract_cache[symbol] = ak.stock_financial_abstract(symbol=symbol)
    return _abstract_cache[symbol]


# —— 港股财报（akshare 东财港股指标接口，列名为英文代码，做中文映射）——
_HK_COLMAP = {
    "营业总收入": "OPERATE_INCOME", "营业收入": "OPERATE_INCOME", "营收": "OPERATE_INCOME",
    "归母净利润": "HOLDER_PROFIT", "净利润": "HOLDER_PROFIT", "毛利": "GROSS_PROFIT",
    "毛利率": "GROSS_PROFIT_RATIO", "销售净利率": "NET_PROFIT_RATIO",
    "净资产收益率(ROE)": "ROE_AVG", "ROE": "ROE_AVG",
    "营业总收入增长率": "OPERATE_INCOME_YOY", "归属母公司净利润增长率": "HOLDER_PROFIT_YOY",
    "资产负债率": "DEBT_ASSET_RATIO", "流动比率": "CURRENT_RATIO",
}
_HK_AMOUNT = {"OPERATE_INCOME", "HOLDER_PROFIT", "GROSS_PROFIT"}


def _is_hk(symbol: str) -> bool:
    """6 位=A股；1-5 位=港股。"""
    digits = re.sub(r"\D", "", symbol or "")
    return 0 < len(digits) < 6


def _get_hk_metric(metric: str, symbol: str, periods: int) -> dict:
    sym = re.sub(r"\D", "", symbol).zfill(5)
    df = ak.stock_financial_hk_analysis_indicator_em(symbol=sym, indicator="报告期")
    col = _HK_COLMAP.get(metric)            # 精确匹配优先
    if col is None:
        for k, v in _HK_COLMAP.items():     # 退而求其次：子串匹配
            if k in metric or metric in k:
                col = v
                break
    if col is None or col not in df.columns:
        return {"error": f"港股暂不支持指标“{metric}”。可用：营业总收入/归母净利润/毛利率/"
                         f"销售净利率/净资产收益率(ROE)/营业总收入增长率/资产负债率"}
    df = df.sort_values("REPORT_DATE", ascending=False).head(periods)
    is_amt = col in _HK_AMOUNT
    series = []
    for _, r in df.iterrows():
        v = r[col]
        try:
            v = float(v)
            v = round(v / 1e8, 2) if is_amt else round(v, 4)
        except (TypeError, ValueError):
            v = None
        series.append({"报告期": str(r["REPORT_DATE"])[:10], "值": v})
    out = {"指标": metric, "单位": "亿元" if is_amt else "百分比或比率", "symbol": sym,
           "市场": "港股", "数据_由近到远": series}
    if is_amt:
        out["口径提示"] = "金额为【年内累计值】，比较增长须用同期对比（今年Q1 vs 去年Q1），勿顺序相减"
    return out


def get_financial_metric(metric: str, symbol: str = "300750", periods: int = 8) -> dict:
    """拉取某公司某财务指标最近 N 期的真实数据（A股=akshare财务摘要，港股=东财港股指标）。

    按代码位数自动路由：6 位→A股；1-5 位→港股。

    metric: 指标名，如 营业总收入 / 归母净利润 / 毛利率 / 销售净利率 /
            净资产收益率(ROE) / 营业总收入增长率 / 归属母公司净利润增长率 /
            资产负债率 / 存货周转率 等。
    symbol: 6 位股票代码，默认 300750（宁德时代）。
    periods: 取最近几个报告期。
    """
    if _is_hk(symbol):
        try:
            return _get_hk_metric(metric, symbol, periods)
        except Exception as e:
            return {"error": f"港股财报获取失败：{repr(e)[:100]}"}
    df = _get_abstract(symbol)
    date_cols = sorted(
        [c for c in df.columns if str(c).isdigit() and len(str(c)) == 8],
        reverse=True,
    )[:periods]

    names = df["指标"].astype(str)
    exact = df[names == metric]
    if len(exact):
        row = exact.iloc[0]                      # 精确匹配优先
    else:
        mask = names.apply(lambda x: metric in x or x in metric)
        if not mask.any():
            return {"error": f"未找到指标“{metric}”。常用：营业总收入/归母净利润/毛利率/"
                             f"销售净利率/净资产收益率(ROE)/营业总收入增长率/资产负债率"}
        cands = df[mask]
        # 模糊匹配时取名字与查询长度最接近的，避免“营业总收入增长率”被抢成“营业总收入”
        row = cands.iloc[(cands["指标"].astype(str).str.len() - len(metric)).abs().values.argmin()]
    name = str(row["指标"])
    is_amount = name in _AMOUNT_METRICS

    series = []
    for c in date_cols:
        v = row[c]
        try:
            v = float(v)
            v = round(v / 1e8, 2) if is_amount else round(v, 4)
        except (TypeError, ValueError):
            v = None
        series.append({"报告期": str(c), "值": v})

    out = {
        "指标": name,
        "单位": "亿元" if is_amount else "百分比或比率(akshare原始口径)",
        "symbol": symbol,
        "数据_由近到远": series,
    }
    if is_amount:
        out["口径提示"] = "金额为【年内累计值】(Q1→中报→三季报→年报逐期累加)，比较增长须用同期对比(如今年Q1 vs 去年Q1)，勿顺序相减"
    return out


def get_valuation(symbol: str) -> dict:
    """当前估值（A股：东财 stock_value_em 的 PE/PB/PEG/总市值）。港股暂不支持，返回 {}。"""
    if _is_hk(symbol):
        return {}
    try:
        df = ak.stock_value_em(symbol=re.sub(r"\D", "", symbol))
        r = df.iloc[-1]

        def g(k):
            try:
                return round(float(r[k]), 2)
            except (TypeError, ValueError, KeyError):
                return None
        return {"日期": str(r["数据日期"]), "PE_TTM": g("PE(TTM)"), "PE静": g("PE(静)"),
                "PB": g("市净率"), "PEG": g("PEG值"),
                "总市值亿元": round(float(r["总市值"]) / 1e8, 1)}
    except Exception:
        return {}


def get_company_profile(symbol: str) -> dict:
    """公司公开资料（巨潮 CNINFO 官方披露 + 同花顺主营），用于撰写"公司概况"——
    相当于把招股书/官网口径的权威信息喂给写作模型。港股暂不支持，返回 {}。"""
    if _is_hk(symbol):
        return {}
    code = re.sub(r"\D", "", symbol)
    out = {}
    # ① 巨潮 CNINFO 公司概况
    try:
        df = ak.stock_profile_cninfo(symbol=code)
        for k, v in df.iloc[0].to_dict().items():
            sv = str(v).strip()
            if sv and sv.lower() not in ("nan", "none", "-"):
                out[str(k)] = sv[:1200]
    except Exception:
        pass
    # ② 同花顺主营业务介绍（补主营/产品/经营范围）
    if not out.get("主营业务"):
        try:
            z = ak.stock_zyjs_ths(symbol=code)
            for k, v in z.iloc[0].to_dict().items():
                sv = str(v).strip()
                if sv and sv.lower() not in ("nan", "none", "-"):
                    out.setdefault(str(k), sv[:1200])
        except Exception:
            pass
    # ③ 兜底：东财基本信息（行业/上市时间/市值等）
    if not out:
        try:
            info = ak.stock_individual_info_em(symbol=code)
            for _, r in info.iterrows():
                out[str(r["item"])] = str(r["value"]).strip()
        except Exception:
            pass
    return out


def get_top_holders(symbol: str, top: int = 6) -> list:
    """十大股东（名称+持股比例%），取最新报告期。用于画股权结构图。港股暂不支持。"""
    if _is_hk(symbol):
        return []
    code = re.sub(r"\D", "", symbol)
    try:
        df = ak.stock_main_stock_holder(stock=code)
    except Exception:
        return []
    try:
        df = df.dropna(subset=["持股比例"])
        if "截至日期" in df.columns and len(df):
            df = df[df["截至日期"] == df["截至日期"].max()]
        df = df.sort_values("持股比例", ascending=False).head(top)
        out = []
        for _, r in df.iterrows():
            out.append({"name": str(r["股东名称"]).strip(), "pct": round(float(r["持股比例"]), 2)})
        return out
    except Exception:
        return []


def fetch_company_site(url: str, timeout: int = 10) -> str:
    """抓公司官网首页正文（去标签/脚本），给"公司概况"补增量信息。best-effort，失败返回空串。"""
    if not url:
        return ""
    if not url.startswith("http"):
        url = "http://" + url.strip()
    try:
        import urllib.request
        import html as _h
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research-agent)"})
        raw = urllib.request.urlopen(req, timeout=timeout).read()
        page = None
        for enc in ("utf-8", "gbk", "gb2312"):
            try:
                page = raw.decode(enc)
                break
            except Exception:
                continue
        if page is None:
            page = raw.decode("utf-8", "ignore")
        page = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", page)
        text = re.sub(r"(?s)<[^>]+>", " ", page)
        text = _h.unescape(re.sub(r"\s+", " ", text)).strip()
        return text[:2500]
    except Exception:
        return ""


_code_name_cache = None


def resolve_symbol(name: str) -> str:
    """公司简称 → 6 位 A 股代码（akshare 全 A 股名称表，带缓存+重试）。查不到返回空串。"""
    global _code_name_cache
    if not name:
        return ""
    if _code_name_cache is None:
        import time as _t
        for _ in range(3):
            try:
                _code_name_cache = ak.stock_info_a_code_name()
                break
            except Exception:
                _t.sleep(2)
    if _code_name_cache is None:
        return ""
    hit = _code_name_cache[_code_name_cache["name"].astype(str).str.contains(name, na=False)]
    return str(hit.iloc[0]["code"]) if len(hit) else ""


# —— 占位：将来接 Wind 后在此新增，如 ——
# def get_capacity(symbol): ...        # 产能（Wind 经营数据）
# def get_consensus_eps(symbol): ...   # 一致预期（Wind）
# 这些不可得的经营/前瞻数据，agent 会自动标“无公开数据可核验，待补充”。


if __name__ == "__main__":
    import sys, json
    sys.stdout.reconfigure(encoding="utf-8")
    for m in ["营业总收入", "毛利率", "销售净利率", "营业总收入增长率"]:
        print(json.dumps(get_financial_metric(m, periods=5), ensure_ascii=False))
