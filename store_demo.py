# -*- coding: utf-8 -*-
"""数据源商店 自测 Demo —— 独立跑，不碰主程序。

跑法：
    streamlit run store_demo.py --server.port 8503

页面顶部是「数据源商店」面板（render_store()），底部有一个调试区，
实时打印 session_state 里所有 en_/cred_ 键，用来验证「集成契约」：
启用某源后会出现 en_<id>=True，填凭证后出现 cred_<id>_<字段key>=...。
"""
import streamlit as st

import datasource_store

st.set_page_config(page_title="数据源商店 Demo", page_icon="🛒", layout="wide")

st.title("📊 数据源商店 · 自测")
st.caption("Coze 风格：浏览/搜索/筛选数据源 → 添加 → 在『我的数据源』填 key / 自行添加")

# ① 入口面板（app.py 实际接入时就调这一行）
datasource_store.render_store()

# ② 调试：验证集成契约（en_<id> / cred_<id>_<key> 写进了 session_state）
st.divider()
with st.expander("🔎 调试：session_state 里的 en_ / cred_ 键（= app.py 生成时会读的）",
                 expanded=True):
    snap = {k: v for k, v in st.session_state.items()
            if str(k).startswith(("en_", "cred_"))}
    st.json(snap or {"(空)": "还没启用任何源——去商店点『添加』试试"})
