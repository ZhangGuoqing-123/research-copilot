# -*- coding: utf-8 -*-
"""AI 研报生成 Agent —— Streamlit 前端。
运行: streamlit run app.py
"""
import base64
import html as _html
import re
import traceback

import streamlit as st

import agent
import chart_maker
import datasource_store
import datasources
import extract
import history_store
import report_reader
import report_writer
import tools


def _md_to_html(md: str) -> str:
    """把研报 markdown 转成紧凑、正常字号的 HTML（避免 st.markdown 把标题渲成巨大横幅）。"""
    def fmt(t):
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _html.escape(t, quote=False))

    out, in_ul = [], False

    def close_ul():
        nonlocal in_ul
        if in_ul:
            out.append("</ul>"); in_ul = False

    for raw in md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("# "):
            close_ul(); out.append(f'<div style="font-size:16px;font-weight:700;color:#1F3B57;margin:6px 0 6px">{fmt(line[2:].strip())}</div>')
        elif line.startswith("## "):
            close_ul(); out.append(f'<div style="font-size:13.5px;font-weight:700;color:#1F3B57;margin:11px 0 3px">{fmt(line[3:].strip())}</div>')
        elif line.startswith("### "):
            close_ul(); out.append(f'<div style="font-size:12.5px;font-weight:700;margin:7px 0 2px">{fmt(line[4:].strip())}</div>')
        elif line.strip() == "---":
            close_ul(); out.append('<hr style="margin:9px 0;border:none;border-top:1px solid #e0e0e0">')
        elif line.lstrip().startswith(("- ", "• ", "* ")):
            if not in_ul:
                out.append('<ul style="margin:2px 0 2px 18px;padding:0">'); in_ul = True
            out.append(f'<li style="font-size:12.5px;line-height:1.65;margin:2px 0">{fmt(line.lstrip()[2:].strip())}</li>')
        else:
            close_ul(); out.append(f'<div style="font-size:12.5px;line-height:1.75;margin:4px 0">{fmt(line.strip())}</div>')
    close_ul()
    return "".join(out)


st.set_page_config(page_title="研报 Copilot", page_icon="📊", layout="wide")

# —— 机构级视觉（专业配色/字体/排版，去掉默认"玩具感"）——
st.markdown("""<style>
/* 只设在 .stApp，不用 * 通配——否则会覆盖 Streamlit 图标字体导致图标变成"upload"等文字 */
.stApp { font-family: "Microsoft YaHei", -apple-system, "Segoe UI", Roboto, sans-serif; }
.block-container { padding-top: 2.2rem; max-width: 1180px; }
section[data-testid="stSidebar"] { background: #F4F6F9; border-right: 1px solid #E5E9EF; }
section[data-testid="stSidebar"] .block-container { padding-top: 1rem; }
h1,h2,h3,h4 { color: #16314B; letter-spacing: .3px; }
/* 按钮：克制的机构风 */
.stButton > button {
  border-radius: 7px; border: 1px solid #D3DAE3; font-weight: 500;
  color: #2B3A4B; background: #FFFFFF; transition: all .15s;
}
.stButton > button:hover { border-color: #16314B; color: #16314B; background: #F4F7FB; }
.stButton > button[kind="primary"] {
  background: #16314B; border-color: #16314B; color: #FFFFFF;
}
.stButton > button[kind="primary"]:hover { background: #21496E; }
.stButton > button[kind="tertiary"] { border: none; color: #34465A; background: transparent; text-align: left; }
.stButton > button[kind="tertiary"]:hover { background: #E9EEF4; color: #16314B; }
/* 表格更像研报 */
table { font-size: 12.5px; }
thead th { background: #16314B !important; color: #fff !important; }
/* 状态条/分隔 */
hr { border-color: #E5E9EF; }
[data-testid="stStatusWidget"] { border-radius: 8px; }
</style>""", unsafe_allow_html=True)

st.markdown("""<div style="display:flex;align-items:center;gap:13px;padding:2px 0 10px;
 border-bottom:2px solid #16314B;margin-bottom:14px">
 <div style="width:38px;height:38px;border-radius:9px;background:#16314B;color:#fff;
  display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700">研</div>
 <div><div style="font-size:21px;font-weight:800;color:#16314B;letter-spacing:1px">研报 Copilot</div>
 <div style="font-size:12px;color:#5B6573;margin-top:1px">机构级 AI 投研助手 · 会议纪要 → 公司识别 → 数据核验/补充 → 成稿</div>
 </div></div>""", unsafe_allow_html=True)

# 自管状态（不绑控件 key，避免 Streamlit 回收清空）
for _k in ["doc_text", "company", "symbol", "industry"]:
    st.session_state.setdefault(_k, "")


@st.fragment
def _render_sidebar():
    """侧边栏内容（@st.fragment：其内交互只刷新自身、不打断正在跑的研报生成）。
    注意：fragment 不能往 st.sidebar 这类外部容器写控件，故本函数直接写当前容器，
    由调用方用 `with st.sidebar:` 包起来。"""
    n_on = sum(1 for s in datasources.list_sources()
               if s["id"] == "akshare" or st.session_state.get(f"en_{s['id']}"))
    if st.button(f"🛒 数据源商店（已启用 {n_on}）", use_container_width=True,
                 help="浏览并启用数据源插件，可自行添加；agent 核验时会用上"):
        st.session_state["show_store"] = True
        st.session_state.pop("view_id", None)   # 进商店时退出历史查看，避免互相挡住
        st.rerun(scope="app")

    st.markdown("##### 🕘 历史研报")
    hist = history_store.list_all()
    if not hist:
        st.caption("还没有生成过研报，生成后自动出现在这里。")
    cur_view = st.session_state.get("view_id")
    for r in hist:
        c1, c2 = st.columns([6, 1])
        active = cur_view == r["id"]
        label = ("● " if active else "") + str(r.get("title", r["id"]))
        if c1.button(label, key=f"open_{r['id']}", use_container_width=True,
                     type="tertiary", help=r.get("time_label", "")):
            st.session_state["view_id"] = r["id"]
            st.session_state.pop("show_store", None)   # 看历史时关掉商店面板
            st.rerun(scope="app")
        if c2.button("✕", key=f"hdel_{r['id']}", type="tertiary"):
            history_store.delete(r["id"])
            if cur_view == r["id"]:
                st.session_state.pop("view_id", None)
            st.rerun(scope="app")


def _collect_sources_config() -> dict:
    """从 session_state 读侧边栏的勾选/凭证，拼出 sources_config（生成时调用）。"""
    cfg = {}
    for s in datasources.list_sources():
        sid = s["id"]
        enabled = bool(st.session_state.get(f"en_{sid}", sid == "akshare" or s.get("默认开")))
        creds = {fld["key"]: st.session_state.get(f"cred_{sid}_{fld['key']}", "")
                 for fld in s.get("凭证字段", [])}
        cfg[sid] = {"enabled": enabled, "credentials": creds}
    return cfg


def _inject_charts_md(md: str, charts: list) -> str:
    """把图表 base64 内联进 markdown，**按章节摆**（公司图→公司概况、产业链/同业→行业、财务图→财务），
    **一行两个**。返回值仅供"看"，送 AI 修订的仍是不含图的原始 md。"""
    if not charts:
        return md
    lines = md.splitlines()
    inserts = report_writer.plan_chart_placement(lines, charts)   # {行索引: [图路径]}

    def _cell(cp, n):
        try:
            b64 = base64.b64encode(open(cp, "rb").read()).decode()
        except Exception:
            return None
        cap = report_writer._chart_caption(cp)
        return ("<div style='flex:1;min-width:0;text-align:center'>"
                f"<div style='font-weight:600;color:#1F3B57;font-size:13px;margin:4px 0'>图{n}：{cap}</div>"
                f"<img src='data:image/png;base64,{b64}' style='max-width:100%;border:1px solid #eee;border-radius:6px'/>"
                "<div style='color:#888;font-size:11px'>资料来源：公司财报、akshare/公开资料</div></div>")

    def _chunk(paths, n0):
        cells, n = [], n0
        for p in paths:
            c = _cell(p, n)
            if c:
                cells.append(c); n += 1
        if not cells:
            return "", n
        rows = ["<div style='display:flex;gap:14px;margin:10px 0'>" + "".join(cells[k:k + 2]) + "</div>"
                for k in range(0, len(cells), 2)]
        return "\n\n" + "\n".join(rows) + "\n\n", n

    out, fig = [], 1
    for i, line in enumerate(lines):
        if i in inserts:
            chunk, fig = _chunk(inserts[i], fig)
            if chunk:
                out.append(chunk)
        out.append(line)
    if len(lines) in inserts:
        chunk, fig = _chunk(inserts[len(lines)], fig)
        if chunk:
            out.append(chunk)
    return "\n".join(out)


def _show_report(md, company, symbol, industry="", charts=None, hist_id=None, key="rpt"):
    """统一的研报展示：下载 Word + 飞书式阅览器（图表内联在正文 + 选中批注→AI 批量改稿闭环）。"""
    try:
        docx_bytes = report_writer.md_to_docx(md, company, symbol, charts or None)
        st.download_button(
            "⬇️ 下载 Word 研报 (.docx)", docx_bytes,
            file_name=f"{company or '研报'}_调研点评研报.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True, key=f"dl_{key}")
    except Exception:
        pass
    st.caption("👇 在正文里选中任意文字即可高亮批注；批注完点「提交给 AI 批量修改」，AI 只改你标注的句段")
    edits = report_reader.render_reader(_inject_charts_md(md, charts), key=key)
    if edits:
        with st.spinner(f"AI 正在按 {len(edits)} 条批注修订研报…"):
            new_md = report_writer.revise_batch(md, edits, company=company,
                                                symbol=symbol, industry=industry)
        if hist_id:
            history_store.update_md(hist_id, new_md)
        if st.session_state.get("cur") and st.session_state["cur"].get("hist_id") == hist_id:
            st.session_state["cur"]["md"] = new_md
        st.toast(f"已按 {len(edits)} 条批注修订完成")
        st.rerun()


with st.sidebar:
    _render_sidebar()

# 数据源商店面板（Coze 式：点侧边栏入口 → 主区展开商店/我的数据源）
if st.session_state.get("show_store"):
    if st.button("🔙 返回研报"):
        st.session_state["show_store"] = False; st.rerun()
    datasource_store.render_store()
    st.stop()

# 历史研报查看模式：选了某条历史 → 用阅览器展示它（可继续批注修订），不进入上传流程
if st.session_state.get("view_id"):
    _rec = history_store.load(st.session_state["view_id"])
    if not _rec:
        st.session_state.pop("view_id", None); st.rerun()
    if st.button("🔙 返回生成"):
        st.session_state.pop("view_id", None); st.rerun()
    st.markdown(f"### 📄 {_rec.get('title', '')}"
                + (f"　·　{_rec.get('industry')}" if _rec.get("industry") else ""))
    st.caption(f"生成于 {_rec.get('time_label', '')}（历史记录）")
    _show_report(_rec["md"], _rec.get("company", ""), _rec.get("symbol", ""),
                 _rec.get("industry", ""), charts=None, hist_id=_rec["id"],
                 key=f"hist_{_rec['id']}")
    st.stop()

uploaded = st.file_uploader(
    "📎 上传会议纪要（可多选，Word / PDF / txt）",
    type=["docx", "pdf", "txt"], accept_multiple_files=True,
)
if uploaded:
    names = [f.name for f in uploaded]
    if st.session_state.get("_uploaded_names") != names:
        parts, errs = [], []
        for f in uploaded:
            try:
                parts.append(f"【纪要：{f.name}】\n{extract.extract_text(f)}")
            except Exception as e:
                errs.append(f"{f.name}（{e}）")
        st.session_state["doc_text"] = "\n\n========\n\n".join(parts)
        st.session_state["_uploaded_names"] = names
        if parts:
            with st.spinner("识别公司中…"):
                det = agent.detect_company(st.session_state["doc_text"])
            st.session_state["company"] = det.get("company", "")
            st.session_state["symbol"] = det.get("symbol", "")
            st.session_state["industry"] = det.get("industry", "")
        if errs:
            st.error("以下文件解析失败：" + "；".join(errs))

if st.session_state["doc_text"]:
    if st.session_state["company"]:
        ind = st.session_state["industry"]
        st.info(f"识别到公司：**{st.session_state['company']}"
                f"（{st.session_state['symbol'] or '未识别到代码，请在下方补全'}）**"
                + (f"　·　行业：**{ind}**（将按该行业研报结构生成）" if ind else ""))
    if not st.session_state["symbol"]:
        st.session_state["symbol"] = st.text_input(
            "请填写股票代码（A股6位 / 港股5位；美股暂不支持）",
            value=st.session_state["symbol"]).strip()

    st.session_state["doc_text"] = st.text_area(
        "会议纪要内容（可编辑）", value=st.session_state["doc_text"], height=280)

    if st.button("🚀 开始生成研报", type="primary", use_container_width=True):
        company = (st.session_state["company"] or "该公司").strip()
        symbol = st.session_state["symbol"].strip()
        industry = st.session_state["industry"]
        text = st.session_state["doc_text"]
        if not symbol:
            st.warning("请先填写股票代码（A股6位 / 港股5位）"); st.stop()
        try:
            with st.status("① 提炼观点…", expanded=True) as s:
                claims = agent.extract_claims(text, company)
                for c in claims:
                    st.write(f"- `{c.get('类型', '未分类')}`　{c.get('观点', '')}")
                s.update(label=f"① 提炼完成：共 {len(claims)} 条观点", state="complete")

            with st.status(f"② 数据核对中（{company} {symbol}）…", expanded=True) as s:
                log_box, logs = st.empty(), []

                def on_event(msg):
                    logs.append("• " + msg); log_box.code("\n".join(logs))

                verdicts = agent.verify(claims, company, symbol, industry, on_event=on_event,
                                        sources_config=_collect_sources_config())
                s.update(label="② 数据核对完成", state="complete")

            with st.status("③ 拉估值、生成图表、撰写研报…", expanded=False) as s:
                valuation = tools.get_valuation(symbol)
                charts = report_writer.build_structure_diagrams(company, symbol, industry)  # 发展历程/股权/产业链
                charts += report_writer.build_peer_comparison(company, symbol, industry)   # #2 同业对比图
                charts += chart_maker.make_charts(company, symbol)
                charts += report_writer.build_evidence_charts(symbol, verdicts)  # #1 经营指标交叉验证图
                md = report_writer.build_markdown(company, symbol, verdicts, industry, valuation)
                hid = history_store.save(company, symbol, industry, md)  # 存进历史研报
                s.update(label="③ 研报已生成", state="complete")

            # 存为当前研报，rerun 后用阅览器常驻展示（支持选中→批注→AI 批量改稿）
            st.session_state["cur"] = {"md": md, "company": company, "symbol": symbol,
                                       "industry": industry, "charts": charts, "hist_id": hid}
            st.rerun()
        except Exception:
            st.error("生成出错了，详情如下（截图发我即可）：")
            st.code(traceback.format_exc())
else:
    st.caption("⬆️ 请先上传会议纪要（可一次多份），系统会自动识别公司并生成研报")

# 当前研报常驻展示（生成后）：飞书式阅览器 + 选中批注 → AI 批量改稿闭环
if st.session_state.get("cur"):
    _cur = st.session_state["cur"]
    st.divider()
    st.markdown(f"### 📄 {_cur['company']}（{_cur['symbol']}）研报"
                + (f"　·　{_cur['industry']}" if _cur.get("industry") else ""))
    _show_report(_cur["md"], _cur["company"], _cur["symbol"], _cur.get("industry", ""),
                 _cur.get("charts"), _cur.get("hist_id"), key="cur_rpt")
