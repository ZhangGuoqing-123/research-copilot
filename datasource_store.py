# -*- coding: utf-8 -*-
"""数据源「商店」面板（Coze 技能商店风格的独立组件）。

入口：render_store()  —— app.py 调它即渲染整个面板（两个 Tab）。

数据来自两处，合并展示：
  1) 连接型插件   datasources.list_sources()  —— 真能取数（有 API 适配器）。
  2) 蒸馏数据源目录 datasource_playbook.json   —— 几十个真实研报里出现的机构，
     多为"知道去哪查"的参考源，未必有现成 API。

集成契约（务必沿用 app.py 现有 _collect_sources_config 的约定，否则选了不生效）：
  - 连接型插件启用布尔写  st.session_state[f"en_{source_id}"]
  - 凭证字符串写          st.session_state[f"cred_{source_id}_{字段key}"]
  这恰好就是 datasources.build_toolset(config) 吃的形状。
"""
import html as _html
import json
import os
import re

import streamlit as st

import datasources

_PLAYBOOK_FILE = "datasource_playbook.json"

# 接入方式 → (标签文字, 标签配色类)
_ACCESS_TAG = {
    "builtin": ("内置免费", "ok"),
    "api_key": ("填 key 可接入", "ok"),
    "local_client": ("需本机客户端", "warn"),
    "custom_api": ("自定义·可接入", "ok"),
}


# ============================ 数据加载 ============================
@st.cache_data(show_spinner=False)
def _load_playbook_sources():
    """读蒸馏目录，把所有出现过的『数据源』机构去重铺成卡片。
    返回 [{id, 名称, 说明, 可得性, 行业集合, 指标集合, kind:"reference"}]，按名称排序。
    """
    path = _PLAYBOOK_FILE if os.path.exists(_PLAYBOOK_FILE) else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), _PLAYBOOK_FILE)
    if not os.path.exists(path):
        return []
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []

    agg = {}  # 归一化名(去空格小写) -> 聚合信息；合并 "QY Research" 与 "QYResearch" 这类同名
    for ind in data.get("playbook", []):
        industry = (ind.get("行业") or "").strip()
        for m in ind.get("指标数据源", []):
            metric = (m.get("指标") or "").strip()
            avail = (m.get("可得性") or "").strip()
            for raw in m.get("数据源", []):
                name = (raw or "").strip()
                if not name:
                    continue
                key = re.sub(r"\s+", "", name).lower()
                slot = agg.setdefault(key, {"名称": name, "industries": set(),
                                            "metrics": set(), "avails": set()})
                if industry:
                    slot["industries"].add(industry)
                if metric:
                    slot["metrics"].add(metric)
                if avail:
                    slot["avails"].add(avail)

    out, used_ids = [], set()
    for key, slot in agg.items():
        name = slot["名称"]
        sid = "pb_" + re.sub(r"\s+", "", name)[:40]
        while sid in used_ids:          # id 唯一性兜底，杜绝按钮 key 撞车
            sid += "_x"
        used_ids.add(sid)
        industries = sorted(slot["industries"])
        metrics = sorted(slot["metrics"])
        # 说明：所属行业 + 它在研报里支撑哪些指标
        desc_parts = []
        if industries:
            desc_parts.append("行业：" + "、".join(industries[:3])
                              + ("…" if len(industries) > 3 else ""))
        if metrics:
            desc_parts.append("指标：" + "、".join(metrics[:2])
                              + ("…" if len(metrics) > 2 else ""))
        avail = "、".join(sorted(slot["avails"])) or "参考源"
        out.append({
            "id": sid,
            "名称": name,
            "说明": "；".join(desc_parts) or "研报常用数据来源",
            "可得性": avail,
            "行业列表": industries,
            "指标列表": metrics,
            "kind": "reference",
        })
    out.sort(key=lambda x: x["名称"])
    return out


def _connectors():
    """连接型插件（datasources.list_sources()），统一打 kind 标记。"""
    out = []
    for s in datasources.list_sources():
        out.append({**s, "kind": "connector"})
    return out


# ============================ 样式 ============================
_CSS = """
<style>
.dss-wrap { margin-top: 2px; }
.dss-grid { display:flex; flex-wrap:wrap; gap:0; }
.dss-card {
  border:1px solid #e8ebf0; border-radius:14px; padding:14px 15px 12px;
  background:#ffffff; height:152px; display:flex; flex-direction:column;
  box-shadow:0 1px 2px rgba(31,59,87,.04); transition:box-shadow .15s, border-color .15s;
}
.dss-card:hover { box-shadow:0 4px 14px rgba(31,59,87,.10); border-color:#cdd6e4; }
.dss-head { display:flex; align-items:center; gap:10px; margin-bottom:8px; }
.dss-ico {
  width:38px; height:38px; border-radius:11px; flex:0 0 38px;
  display:flex; align-items:center; justify-content:center;
  color:#fff; font-weight:700; font-size:16px; letter-spacing:.5px;
}
.dss-name {
  font-size:13.5px; font-weight:700; color:#1F3B57; line-height:1.25;
  display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;
  overflow:hidden;
}
.dss-desc {
  font-size:11.5px; color:#6b7787; line-height:1.5; flex:1 1 auto;
  display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden;
}
.dss-tags { margin-top:8px; }
.dss-tag {
  display:inline-block; font-size:10.5px; padding:2px 8px; border-radius:20px;
  margin-right:5px; font-weight:600;
}
.dss-tag.ok   { background:#e7f6ee; color:#1f8a52; }
.dss-tag.warn { background:#fff3e2; color:#c47e16; }
.dss-tag.ref  { background:#eef1f6; color:#6b7787; }
.dss-mine .dss-card { background:#fbfcfe; }
</style>
"""

_PALETTE = ["#5B8DEF", "#9B6BEF", "#EF6BA4", "#3FB6A8", "#EFA13F",
            "#6BB5EF", "#7C7FEF", "#52A36B", "#E0795B", "#4F9DA6"]


def _color_for(name):
    h = sum(ord(c) for c in (name or "x"))
    return _PALETTE[h % len(_PALETTE)]


def _initial(name):
    """图标占位：取首个英文字母大写，否则取首个汉字。"""
    for ch in (name or ""):
        if ch.isascii() and ch.isalpha():
            return ch.upper()
    for ch in (name or ""):
        if "一" <= ch <= "鿿":
            return ch
    return (name or "?")[:1].upper() or "?"


def _esc(t):
    return _html.escape(str(t or ""), quote=True)


def _card_html(name, desc, tags):
    """tags: list of (text, cls). 返回单卡 HTML（不含外层列容器）。"""
    color = _color_for(name)
    ico = _esc(_initial(name))
    tag_html = "".join(
        f'<span class="dss-tag {cls}">{_esc(txt)}</span>' for txt, cls in tags)
    return (
        f'<div class="dss-card">'
        f'<div class="dss-head">'
        f'<div class="dss-ico" style="background:{color}">{ico}</div>'
        f'<div class="dss-name">{_esc(name)}</div></div>'
        f'<div class="dss-desc">{_esc(desc)}</div>'
        f'<div class="dss-tags">{tag_html}</div>'
        f'</div>')


# ============================ 商店 Tab ============================
def _industry_options(refs):
    inds = set()
    for r in refs:
        inds.update(r.get("行业列表", []))
    return ["全部行业"] + sorted(inds)


def _render_store_tab():
    refs = _load_playbook_sources()
    conns = _connectors()

    c1, c2, c3 = st.columns([3, 2, 2])
    kw = c1.text_input("搜索数据源", key="dss_kw",
                       placeholder="搜名称 / 行业 / 指标，如 半导体 / SMM / 流量").strip()
    industry = c2.selectbox("行业筛选", _industry_options(refs), key="dss_ind")
    kind_sel = c3.selectbox("类型", ["全部", "可接入插件", "参考源"], key="dss_kind")

    # 已添加状态（连接型：看 en_<id>；参考源：看是否已转成自定义源）
    user_names = {u["名称"] for u in datasources.load_user_sources()}

    def matched(name, blob):
        if not kw:
            return True
        k = kw.lower()
        return k in (name or "").lower() or k in (blob or "").lower()

    cards = []  # (sort_key, name, desc, tags, kind, payload)

    # —— 连接型插件 ——
    if kind_sel in ("全部", "可接入插件"):
        for s in conns:
            name = s["名称"]
            blob = name + " " + s.get("说明", "")
            if not matched(name, blob):
                continue
            if industry != "全部行业":
                continue  # 连接型插件不绑定具体行业，按行业筛时不显示
            txt, cls = _ACCESS_TAG.get(s.get("接入方式"), ("可接入", "ok"))
            tags = [(txt, cls)]
            already = bool(st.session_state.get(f"en_{s['id']}")) or s["id"] == "akshare"
            if already:
                tags.append(("已添加", "ref"))
            cards.append(("0_" + name, name, s.get("说明", ""), tags,
                          "connector", s))

    # —— 蒸馏参考源 ——
    if kind_sel in ("全部", "参考源"):
        for r in refs:
            name = r["名称"]
            if industry != "全部行业" and industry not in r.get("行业列表", []):
                continue
            blob = name + " " + r.get("说明", "") + " " + " ".join(
                r.get("行业列表", []) + r.get("指标列表", []))
            if not matched(name, blob):
                continue
            tags = [("参考源", "ref"), (r.get("可得性", ""), "warn")]
            if name in user_names:
                tags.append(("已接入", "ok"))
            cards.append(("1_" + name, name, r.get("说明", ""), tags,
                          "reference", r))

    cards.sort(key=lambda x: x[0])

    st.caption(f"共 {len(cards)} 个数据源　·　可接入插件 "
               f"{sum(1 for c in cards if c[4]=='connector')} 个　·　参考源 "
               f"{sum(1 for c in cards if c[4]=='reference')} 个")

    if not cards:
        st.info("没有匹配的数据源，换个关键词或筛选条件试试。")
        return

    # 3 列网格；每张卡 = HTML 卡面 + 一个原生「添加」按钮（确保能写 session_state）
    ncol = 3
    for row_start in range(0, len(cards), ncol):
        cols = st.columns(ncol, gap="medium")
        for j, col in enumerate(cols):
            idx = row_start + j
            if idx >= len(cards):
                continue
            _, name, desc, tags, kind, payload = cards[idx]
            with col:
                st.markdown('<div class="dss-wrap">' + _card_html(name, desc, tags)
                            + '</div>', unsafe_allow_html=True)
                _render_add_button(kind, payload)


def _render_add_button(kind, payload):
    """卡片底部「添加」按钮。连接型 → 写 en_<id>=True；参考源 → 引导转自定义源。"""
    if kind == "connector":
        sid = payload["id"]
        if sid == "akshare":
            st.button("✓ 内置·恒开", key=f"dss_add_{sid}", disabled=True,
                      use_container_width=True)
            return
        on = bool(st.session_state.get(f"en_{sid}"))
        if on:
            if st.button("✓ 已添加 · 点此移除", key=f"dss_add_{sid}",
                         use_container_width=True):
                st.session_state[f"en_{sid}"] = False
                st.rerun()
        else:
            if st.button("＋ 添加", key=f"dss_add_{sid}", type="primary",
                         use_container_width=True):
                st.session_state[f"en_{sid}"] = True  # 契约：启用布尔
                st.session_state["dss_active_tab"] = "mine"
                st.toast(f"已添加 {payload['名称']}，去『我的数据源』填凭证")
                st.rerun()
    else:  # reference
        name = payload["名称"]
        user_names = {u["名称"] for u in datasources.load_user_sources()}
        if name in user_names:
            st.button("✓ 已接入", key=f"dss_add_{payload['id']}", disabled=True,
                      use_container_width=True)
        else:
            if st.button("＋ 接入此源", key=f"dss_add_{payload['id']}", type="primary",
                         use_container_width=True):
                # 参考源没有现成 API → 直接加入「我的数据源」(可见反馈)，去那里填 endpoint 才能真取数
                src = datasources.add_user_source(name, payload.get("说明", ""), "", True)
                st.session_state[f"en_{src['id']}"] = True
                st.toast(f"已把『{name}』加入「我的数据源」，填上接口地址即可真正取数")
                st.rerun()


# ============================ 我的数据源 Tab ============================
def _render_mine_tab():
    conns = _connectors()
    enabled_conns = [s for s in conns
                     if s["id"] == "akshare" or st.session_state.get(f"en_{s['id']}")]

    st.markdown("##### 已启用的连接型插件")
    if not enabled_conns:
        st.caption("还没启用任何插件。去『数据源商店』点卡片上的「添加」即可。")
    for s in enabled_conns:
        sid = s["id"]
        builtin = sid == "akshare"
        txt, cls = _ACCESS_TAG.get(s.get("接入方式"), ("可接入", "ok"))
        with st.container(border=True):
            top = st.columns([6, 2, 2])
            top[0].markdown(f"**{s['名称']}**　<span class='dss-tag {cls}'>{txt}</span>",
                            unsafe_allow_html=True)
            top[1].caption(s.get("可得性", ""))
            if builtin:
                top[2].caption("内置·恒开")
            else:
                if top[2].button("移除", key=f"dss_rm_{sid}", use_container_width=True):
                    st.session_state[f"en_{sid}"] = False
                    st.rerun()
            st.caption(s.get("说明", ""))
            # 凭证字段（契约：cred_<id>_<字段key>）
            for fld in s.get("凭证字段", []):
                st.text_input(fld.get("label", fld["key"]), type="password",
                              key=f"cred_{sid}_{fld['key']}", help=fld.get("help", ""),
                              placeholder="在此填入，生成研报时自动带上")
            if s.get("接入方式") == "local_client":
                st.caption("⚠️ 需本机装客户端并登录、账号开通 API 权限，云端点不亮。")
            if s.get("自定义") and st.button("🗑 删除此自定义源", key=f"dss_del_{sid}"):
                datasources.remove_user_source(sid)
                st.session_state.pop(f"en_{sid}", None)
                st.rerun()

    st.divider()
    st.markdown("##### ➕ 自行添加数据源")
    st.caption("参考源（如 SMM / TrendForce / Clarksons）没有现成 API，"
               "在这里填它的接口地址模板即可变成「可接入」，agent 就能真去取数。")
    with st.form("dss_add_form", clear_on_submit=False):
        n = st.text_input("名称", value=st.session_state.get("dss_prefill_name", ""),
                          placeholder="如 SMM / TrendForce / 我的行业网")
        d = st.text_area("说明（告诉 agent 它给什么数据、适合核验什么）",
                         value=st.session_state.get("dss_prefill_desc", ""),
                         placeholder="如：查有色金属现货价格，核验价格类观点", height=70)
        ep = st.text_input("接口地址模板（可含 {query} 和 {key}）",
                           placeholder="https://api.xxx.com/v1?q={query}&api_key={key}")
        need = st.checkbox("需要 API key", value=True)
        if st.form_submit_button("添加为可接入数据源", type="primary",
                                 use_container_width=True):
            if n.strip():
                src = datasources.add_user_source(n, d, ep, need)
                st.session_state[f"en_{src['id']}"] = True  # 加完即启用
                st.session_state.pop("dss_prefill_name", None)
                st.session_state.pop("dss_prefill_desc", None)
                st.toast(f"已添加并启用 {src['名称']}")
                st.rerun()
            else:
                st.warning("请填名称")


# ============================ 对外入口 ============================
@st.fragment
def _store_panel():
    st.markdown(_CSS, unsafe_allow_html=True)
    tab_store, tab_mine = st.tabs(["🛒 数据源商店", "🧩 我的数据源"])
    with tab_store:
        _render_store_tab()
    with tab_mine:
        _render_mine_tab()


def render_store(title="数据源商店"):
    """app.py 调用入口：渲染整个「数据源商店」面板（两个 Tab）。

    用法（放主区顶部或入口按钮后）：
        import datasource_store
        datasource_store.render_store()

    启用/凭证写入约定（与 app.py 的 _collect_sources_config 完全一致）：
        st.session_state[f"en_{source_id}"]            -> bool   是否启用
        st.session_state[f"cred_{source_id}_{字段key}"] -> str    凭证
    所以这里启用的源会被生成管线的 _collect_sources_config() 自动读到。
    """
    _store_panel()


# 单独跑：streamlit run datasource_store.py --server.port 8503
if __name__ == "__main__":
    st.set_page_config(page_title="数据源商店 Demo", page_icon="🛒", layout="wide")
    st.title("📊 数据源商店")
    st.caption("Coze 风格数据源商店 —— 浏览/添加数据源、填凭证、自行接入参考源")
    render_store()

    with st.expander("🔎 调试：当前 session_state 里的 en_/cred_ 键（验证集成契约）"):
        snap = {k: v for k, v in st.session_state.items()
                if str(k).startswith(("en_", "cred_"))}
        st.json(snap or {"(空)": "还没启用任何源"})
