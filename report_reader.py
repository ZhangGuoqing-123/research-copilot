# -*- coding: utf-8 -*-
"""飞书(Lark)文档风格的「研报阅览器」组件（隔离模块，绝不改写 app.py）。

公开 API
--------
render_reader(markdown: str, key: str = "reader") -> list[dict]
    用 Streamlit 自定义 HTML/JS 组件渲染一个可交互的研报阅读器：
      · markdown 在 Python 侧用 `markdown` 库预渲染成干净 HTML 文档版式；
      · 用户在正文里选中文字 → 黄色底色高亮 + 浮出「＋ 批注」按钮；
      · 点批注 → 输入意见 → 固定黄色高亮 + 右侧栏出现批注卡片（带连接锚点）；
      · 工具栏「提交给 AI 批量修改 (N)」→ 通过 Streamlit.setComponentValue 回传
        [{"selected": 选中原文, "comment": 批注}, ...]；未提交时返回 []。
      · 内联批注 〔核对：…〕 渲染成独立的灰色弱化样式，不干扰选区。

集成（app.py 研报展示位）示例
-----------------------------
    import report_reader, report_writer
    md = st.session_state["report_md"]          # 替换原来的 st.markdown(_md_to_html(md))
    edits = report_reader.render_reader(md, key="rpt")
    if edits:
        new_md = report_writer.revise_batch(
            md, edits, company=company, symbol=symbol, industry=industry)
        st.session_state["report_md"] = new_md
        st.rerun()                              # 用修订后的 markdown 重渲染阅读器
"""
import html as _html
import json
import os
import re

import markdown as _md
import streamlit.components.v1 as components

# 内联核对批注：〔核对：…〕——与 report_writer 保持一致
_ANNOT_RE = re.compile(r"〔核对：[^〕]*〕")

_COMPONENT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reader_component")

# 声明自定义组件（指向本地静态目录，无需 npm / dev server）
_reader_component = components.declare_component("report_reader", path=_COMPONENT_DIR)


def _md_to_html(md: str) -> str:
    """Python 侧把研报 markdown 预渲染成 HTML（比在 JS 里转更稳）。
    内联批注 〔核对：…〕 替换成独立的灰色弱化 span，避免干扰选区。"""
    holders = {}

    def _hold(m):
        token = f"@@ANNOT{len(holders)}@@"
        holders[token] = m.group()
        return token

    protected = _ANNOT_RE.sub(_hold, md or "")
    body = _md.markdown(protected, extensions=["extra", "sane_lists", "nl2br"])
    for token, raw in holders.items():
        inner = _html.escape(raw)
        body = body.replace(
            token, f'<span class="rv-annot" contenteditable="false">{inner}</span>')
    # 表格全宽 + 机构风样式（券商研报表格观感）
    style = (
        "<style>"
        "table{width:100%;border-collapse:collapse;margin:12px 0;font-size:13px}"
        "thead th{background:#16314B;color:#fff;padding:7px 10px;text-align:center;"
        "border:1px solid #16314B;font-weight:600}"
        "td{border:1px solid #E2E7EE;padding:6px 10px;text-align:center;color:#2B3A4B}"
        "tbody tr:nth-child(even){background:#F6F8FB}"
        "th:first-child,td:first-child{text-align:left}"
        "</style>")
    return style + body


def render_reader(markdown: str, key: str = "reader") -> list[dict]:
    """渲染飞书风格研报阅读器；提交时返回 [{"selected","comment"}, ...]，否则 []。"""
    doc_html = _md_to_html(markdown or "")
    result = _reader_component(doc=doc_html, key=key, default=None)

    if result and isinstance(result, dict) and result.get("action") == "submit":
        clean = []
        for e in (result.get("edits") or []):
            sel = (e.get("selected") or "").strip()
            cmt = (e.get("comment") or "").strip()
            if sel and cmt:
                clean.append({"selected": sel, "comment": cmt})
        return clean
    return []
