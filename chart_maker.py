# -*- coding: utf-8 -*-
"""从 akshare 财务时间序列生成研报财务图表（PNG），对标真实券商研报：
- 绝对值必配相对值（柱=绝对额，折线=同比/比率，双坐标轴）；
- 多张小图，供一行两个排版。
生成：①营收+同比 ②归母净利+同比 ③毛利率·净利率 ④ROE·资产负债率。
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import tools

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

_BAR = "#C0392B"      # 绝对值柱（红）
_LINE = "#D4A017"     # 相对值折线（金）
_L2 = "#1F3B57"       # 第二条折线（藏青）
_FIGSIZE = (4.3, 2.9)  # 小图，一行两个


def _annual(metric: str, symbol: str, years: int = 5):
    """某指标最近 N 个年度(12-31)值，由旧到新 → (年份list, 值list)。"""
    d = tools.get_financial_metric(metric, symbol, periods=24)
    if not d or "error" in d:
        return [], []
    pairs = []
    for r in d.get("数据_由近到远", []):
        p = str(r["报告期"]).replace("-", "")
        if len(p) >= 8 and p[4:8] == "1231" and r["值"] is not None:
            pairs.append((p[:4], r["值"]))
    pairs = pairs[:years][::-1]
    return [a[0] for a in pairs], [a[1] for a in pairs]


def _yoy(vals):
    """同比增速(%)，首期为 None。"""
    out = [None]
    for i in range(1, len(vals)):
        a, b = vals[i], vals[i - 1]
        out.append(round((a / b - 1) * 100, 1) if (b not in (0, None) and a is not None) else None)
    return out


def _bar_yoy(path, title, years, bars, bar_label, yoy):
    """绝对值柱状 + 同比折线（次坐标轴）。"""
    fig, ax = plt.subplots(figsize=_FIGSIZE)
    x = list(range(len(years)))
    ax.bar(x, bars, width=0.55, color=_BAR, label=bar_label)
    for i, v in zip(x, bars):
        if v is not None:
            ax.text(i, v, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x); ax.set_xticklabels(years, fontsize=8)
    ax.tick_params(axis="y", labelsize=8)
    ax2 = ax.twinx()
    ax2.plot(x, yoy, color=_LINE, marker="o", linewidth=1.8, label="同比(%)")
    for i, v in zip(x, yoy):
        if v is not None:
            ax2.text(i, v, f"{v:.0f}%", ha="center", va="bottom", fontsize=7, color=_LINE)
    ax2.tick_params(axis="y", labelsize=8)
    ax.set_title(title, fontsize=10, color=_L2, fontweight="bold")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper left")
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()


def _two_lines(path, title, years, s1, l1, s2, l2):
    """两条比率折线（同一 % 坐标轴）。"""
    fig, ax = plt.subplots(figsize=_FIGSIZE)
    ax.plot(years, s1, marker="o", color=_BAR, linewidth=1.8, label=l1)
    if s2 and any(v is not None for v in s2):
        ax.plot(years, s2, marker="s", color=_L2, linewidth=1.8, label=l2)
    for xx, v in zip(years, s1):
        if v is not None:
            ax.text(xx, v, f"{v:.1f}", ha="center", va="bottom", fontsize=7)
    ax.tick_params(labelsize=8)
    ax.set_title(title, fontsize=10, color=_L2, fontweight="bold")
    ax.legend(fontsize=7); ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()


def make_charts(company: str, symbol: str, outdir: str = "charts") -> list:
    os.makedirs(outdir, exist_ok=True)
    paths = []

    # ① 营收 + 同比
    yr, rev = _annual("营业总收入", symbol)
    if yr and rev:
        p = os.path.join(outdir, f"{symbol}_rev.png")
        _bar_yoy(p, f"{company} 营业收入及同比", yr, rev, "营业收入(亿元)", _yoy(rev))
        paths.append(p)

    # ② 归母净利 + 同比
    yr2, prof = _annual("归母净利润", symbol)
    if yr2 and prof:
        p = os.path.join(outdir, f"{symbol}_profit.png")
        _bar_yoy(p, f"{company} 归母净利润及同比", yr2, prof, "归母净利润(亿元)", _yoy(prof))
        paths.append(p)

    # ③ 毛利率 & 净利率
    yr3, gm = _annual("毛利率", symbol)
    _, nm = _annual("销售净利率", symbol)
    if yr3 and gm:
        p = os.path.join(outdir, f"{symbol}_margin.png")
        _two_lines(p, f"{company} 毛利率与净利率", yr3, gm, "毛利率(%)", nm, "销售净利率(%)")
        paths.append(p)

    # ④ ROE & 资产负债率
    yr4, roe = _annual("净资产收益率(ROE)", symbol)
    _, dar = _annual("资产负债率", symbol)
    if yr4 and roe:
        p = os.path.join(outdir, f"{symbol}_roe.png")
        _two_lines(p, f"{company} ROE 与资产负债率", yr4, roe, "ROE(%)", dar, "资产负债率(%)")
        paths.append(p)

    return paths


def make_peer_chart(path: str, title: str, names: list, revs: list, margins: list) -> str:
    """同业对比图：各公司营收(柱) + 毛利率(折线, 次轴)。"""
    fig, ax = plt.subplots(figsize=_FIGSIZE)
    x = list(range(len(names)))
    ax.bar(x, revs, width=0.55, color=_BAR, label="营业收入(亿元)")
    for i, v in zip(x, revs):
        if v is not None:
            ax.text(i, v, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x); ax.set_xticklabels(names, rotation=20, fontsize=7.5, ha="right")
    ax.tick_params(axis="y", labelsize=8)
    ax2 = ax.twinx()
    mg = [float("nan") if m is None else m for m in margins]
    ax2.plot(x, mg, color=_LINE, marker="o", linewidth=1.8, label="毛利率(%)")
    ax2.tick_params(axis="y", labelsize=8)
    ax.set_title(title, fontsize=10, color=_L2, fontweight="bold")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=7, loc="upper right")
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()
    return path


def make_evidence_chart(symbol: str, idx: int, label: str, points: list,
                        source: str = "", outdir: str = "charts") -> str:
    """经营指标交叉验证图：第三方数据源取到的某指标多期序列（柱）+ 环比(折线, 次轴）。
    points = [[期, 值], ...]。返回 PNG 路径。"""
    os.makedirs(outdir, exist_ok=True)
    pts = points[-8:]
    labels = [str(p[0])[:10] for p in pts]
    vals = [p[1] for p in pts]
    fig, ax = plt.subplots(figsize=_FIGSIZE)
    x = list(range(len(vals)))
    ax.bar(x, vals, width=0.55, color=_BAR, label=(label[:10] or "指标"))
    ax.set_xticks(x); ax.set_xticklabels(labels, rotation=30, fontsize=7, ha="right")
    ax.tick_params(axis="y", labelsize=8)
    ax2 = ax.twinx()
    ax2.plot(x, _yoy(vals), color=_LINE, marker="o", linewidth=1.8, label="环比(%)")
    ax2.tick_params(axis="y", labelsize=8)
    ax.set_title(f"{label[:16]}（{source}）" if source else label[:18],
                 fontsize=9.5, color=_L2, fontweight="bold")
    plt.tight_layout()
    p = os.path.join(outdir, f"{symbol}_evid{idx}.png")
    plt.savefig(p, dpi=130); plt.close()
    return p


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print(make_charts("焦点科技", "002315"))
