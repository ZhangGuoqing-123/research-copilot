# -*- coding: utf-8 -*-
"""结构示意图生成（非财务数据图）：发展历程 timeline、股权结构图、产业链格局图。
这些是研报里"内容丰富"的图——从结构化信息(里程碑/股东/产业链)画，而非 akshare 财务序列。
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

_NAVY = "#16314B"
_BLUE = "#2E5E8C"
_ORANGE = "#E08020"
_LGREY = "#EEF2F7"


def _box(ax, x, y, w, h, text, fc="#FFFFFF", ec=_BLUE, tc=_NAVY, fs=8, bold=False):
    # 柔和投影，增加立体感
    ax.add_patch(mpatches.FancyBboxPatch((x + 0.004, y - 0.007), w, h,
                 boxstyle="round,pad=0.01,rounding_size=0.025", linewidth=0,
                 facecolor="#1F314510", zorder=1))
    ax.add_patch(mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.025",
                                         linewidth=1.1, edgecolor=ec, facecolor=fc, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            color=tc, fontweight=("bold" if bold else "normal"), wrap=True, zorder=3)


def timeline_diagram(path: str, company: str, milestones: list) -> str:
    """发展历程 timeline。milestones=[{'year':'2011','event':'公司成立'}, ...]（按时间升序）。"""
    ms = [m for m in milestones if m.get("year") and m.get("event")][:8]
    if len(ms) < 2:
        return ""
    n = len(ms)
    fig, ax = plt.subplots(figsize=(min(2 + n * 1.25, 11), 3.2))
    ax.axhline(0.5, color=_NAVY, lw=2.5, zorder=1)
    for i, m in enumerate(ms):
        x = (i + 0.5) / n
        ax.plot(x, 0.5, "o", ms=11, color=_ORANGE, mec="white", mew=1.5, zorder=3)
        ax.text(x, 0.565, str(m["year"]), ha="center", va="bottom", fontsize=10,
                fontweight="bold", color=_NAVY)
        up = i % 2 == 0
        ty = 0.30 if up else 0.70
        ax.annotate(str(m["event"])[:34], xy=(x, 0.5), xytext=(x, ty), ha="center",
                    va=("top" if up else "bottom"), fontsize=8, color="#333",
                    wrap=True,
                    bbox=dict(boxstyle="round,pad=0.3", fc=_LGREY, ec=_BLUE, lw=0.8))
    ax.set_title(f"{company} 发展历程", fontsize=11, color=_NAVY, fontweight="bold")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()
    return path


def equity_diagram(path: str, company: str, holders: list, controller: str = "") -> str:
    """股权结构图：上排股东(名称+持股%)→ 箭头 → 下方公司框。holders=[{'name','pct'}]。"""
    hs = [h for h in holders if h.get("name")][:6]
    if not hs:
        return ""
    n = len(hs)
    fig, ax = plt.subplots(figsize=(min(2 + n * 1.7, 11), 3.6))
    cw = 0.86 / n
    comp_x = 0.5 - 0.16
    for i, h in enumerate(hs):
        x = 0.07 + i * (0.86 / n) + (0.86 / n - cw) / 2
        pct = h.get("pct", "")
        pct = f"{pct}%" if pct not in ("", None) and "%" not in str(pct) else (pct or "")
        _box(ax, x, 0.72, cw, 0.18, f"{str(h['name'])[:8]}\n{pct}", fc="#FFFFFF", fs=7.5)
        ax.annotate("", xy=(comp_x + 0.16, 0.40), xytext=(x + cw / 2, 0.72),
                    arrowprops=dict(arrowstyle="-|>", color=_BLUE, lw=1))
    if controller:
        _box(ax, 0.32, 0.90, 0.36, 0.085, f"实际控制人：{controller[:18]}",
             fc="#FDF1E2", ec=_ORANGE, tc=_ORANGE, fs=8, bold=True)
    _box(ax, comp_x, 0.22, 0.32, 0.16, company[:12], fc=_NAVY, ec=_NAVY, tc="white", fs=10, bold=True)
    ax.set_title(f"{company} 股权结构", fontsize=11, color=_NAVY, fontweight="bold")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1.02); ax.axis("off")
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()
    return path


def chain_diagram(path: str, title: str, stages: list) -> str:
    """产业链/业务架构图：横向若干阶段框，每阶段列代表性条目。
    stages=[{'name':'上游：热源供应','items':['热电联产','煤炭供应',...]}, ...]。"""
    sts = [s for s in stages if s.get("name")][:4]
    if len(sts) < 2:
        return ""
    n = len(sts)
    fig, ax = plt.subplots(figsize=(min(2.5 + n * 2.4, 11), 4.0))
    gap = 0.025
    cw = (1 - (n + 1) * gap) / n
    _hdr = [_NAVY, _BLUE, "#3B6EA5", "#5C86B5"]
    for i, s in enumerate(sts):
        x = gap + i * (cw + gap)
        # 分栏淡色底
        ax.add_patch(mpatches.FancyBboxPatch((x - 0.006, 0.06), cw + 0.012, 0.84,
                     boxstyle="round,pad=0.005,rounding_size=0.02", linewidth=0,
                     facecolor=(_LGREY if i % 2 == 0 else "#F6F9FC"), zorder=0))
        _box(ax, x, 0.79, cw, 0.135, str(s["name"])[:14],
             fc=_hdr[i % len(_hdr)], ec=_hdr[i % len(_hdr)], tc="white", fs=9.5, bold=True)
        items = [str(it)[:14] for it in s.get("items", [])][:5]
        ih = 0.115
        for j, it in enumerate(items):
            _box(ax, x + 0.012, 0.635 - j * (ih + 0.022), cw - 0.024, ih, it,
                 fc="#FFFFFF", ec="#C2D0E0", fs=8)
        if i < n - 1:
            ax.annotate("", xy=(x + cw + gap, 0.5), xytext=(x + cw, 0.5),
                        arrowprops=dict(arrowstyle="-|>", color=_ORANGE, lw=2))
    ax.set_title(title[:30], fontsize=11.5, color=_NAVY, fontweight="bold", pad=10)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    plt.tight_layout()
    plt.savefig(path, dpi=130); plt.close()
    return path


if __name__ == "__main__":
    os.makedirs("charts", exist_ok=True)
    timeline_diagram("charts/_demo_timeline.png", "瑞纳智能",
                     [{"year": "1995", "event": "团队进入供热业"}, {"year": "2007", "event": "代理国外供热设备"},
                      {"year": "2008", "event": "瑞纳有限成立"}, {"year": "2012", "event": "推热计量数据节能战略"},
                      {"year": "2021", "event": "创业板IPO"}, {"year": "2025", "event": "智慧供热再领航"}])
    equity_diagram("charts/_demo_equity.png", "瑞纳智能",
                   [{"name": "于大永", "pct": "14.80"}, {"name": "于华丽", "pct": "10.86"},
                    {"name": "长风盈泰", "pct": "3.23"}, {"name": "瑞瀚远", "pct": "3.31"},
                    {"name": "其他股东", "pct": "26.43"}], controller="于大永、于华丽夫妇 61.77%")
    chain_diagram("charts/_demo_chain.png", "供热行业产业链格局",
                  [{"name": "上游：热源供应", "items": ["热电联产", "煤炭供应", "天然气供应"]},
                   {"name": "节能企业", "items": ["仪器仪表", "软件系统", "节能方案"]},
                   {"name": "中游：供热企业", "items": ["区域热力公司", "自有热源企业"]},
                   {"name": "下游：热用户", "items": ["工业企业", "住宅采暖", "公共采暖"]}])
    print("demo 图已生成: charts/_demo_timeline.png / _demo_equity.png / _demo_chain.png")
