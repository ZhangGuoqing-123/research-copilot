# -*- coding: utf-8 -*-
"""研报阅览器独立演示。

跑法：
    streamlit run reader_demo.py --server.port 8502

演示完整闭环：渲染阅读器 → 选中文字高亮 → 加批注 → 右栏卡片 →
「提交给 AI 批量修改」→ report_writer.revise_batch 返回修订后的 markdown →
用新 markdown 重新渲染阅读器。
"""
import os

import streamlit as st

import report_reader

st.set_page_config(page_title="研报阅览器 Demo", layout="wide")

# —— 示例 markdown：优先读项目里的 report.md，否则用内置中文研报示例 ——
_FALLBACK_MD = """# 示例科技（300001）调研点评：AI 业务放量，第二成长曲线打开

> 本报告为演示用示例研报，数据均为虚构，仅用于展示「研报阅览器」交互。

## 主业稳健增长，跨境电商延续高景气

公司主营跨境电商与智能硬件，2025 年实现营业收入 **128 亿元**，同比增长 **23%**，
连续三年保持双位数增长。其中跨境电商业务贡献收入约 86 亿元，毛利率维持在
**32% 左右** 的健康区间，渠道结构持续优化。〔核对：⚠️ 管理层称毛利率 35%，但公开财报近四期均值约 32%，建议以财报为准〕

## AI 产品贡献增量，打开第二成长曲线

公司新一代 AI 硬件产品已于年内量产出货，management 预计 2026 年 AI 相关收入
有望在 2025 年基础上翻倍。我们认为该业务将成为公司未来三年最重要的增长引擎，
带动整体毛利率中枢上移。〔核对：⚠️ 出货量翻倍为前瞻性经营数据，财务接口不可得，建议查分部销量或第三方机构数据〕

## 盈利预测与估值

我们预计公司 2026-2028 年归母净利润分别为 12.5 / 16.8 / 21.3 亿元，
对应当前股价 PE 分别为 28 / 21 / 16 倍，PEG 约 0.9，估值具备吸引力，首次覆盖给予「买入」评级。

## 风险提示

- 海外政策与关税风险；
- AI 新品放量不及预期；
- 行业竞争加剧导致毛利率承压。
"""


def _load_sample() -> str:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report.md")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                txt = f.read().strip()
            if txt:
                return txt
        except Exception:
            pass
    return _FALLBACK_MD


if "demo_md" not in st.session_state:
    st.session_state["demo_md"] = _load_sample()
if "last_edits" not in st.session_state:
    st.session_state["last_edits"] = None

st.markdown("## 研报阅览器 · 交互演示")
st.caption("选中正文文字 → 黄色高亮 + 「＋批注」→ 写意见 → 右栏批注卡片 → 「提交给 AI 批量修改」→ 自动用 revise_batch 修订并刷新。")

col_left, col_right = st.columns([5, 2])

with col_left:
    edits = report_reader.render_reader(st.session_state["demo_md"], key="demo_reader")

with col_right:
    st.markdown("#### 闭环状态")
    if st.session_state["last_edits"]:
        st.success(f"上一轮提交了 {len(st.session_state['last_edits'])} 条批注并已修订。")
        with st.expander("查看上一轮批注清单", expanded=False):
            st.json(st.session_state["last_edits"])
    else:
        st.info("尚未提交批注。请在左侧阅读器中操作。")
    if st.button("↩︎ 重置为原始示例研报", use_container_width=True):
        st.session_state["demo_md"] = _load_sample()
        st.session_state["last_edits"] = None
        st.rerun()
    with st.expander("当前研报 markdown 源码", expanded=False):
        st.code(st.session_state["demo_md"], language="markdown")

# —— 闭环：拿到批注清单 → 调 revise_batch → 用新 markdown 重渲染 ——
if edits:
    st.session_state["last_edits"] = edits
    try:
        import report_writer
        with st.spinner(f"AI 正在按 {len(edits)} 条批注批量修订研报…"):
            new_md = report_writer.revise_batch(
                st.session_state["demo_md"], edits,
                company="示例科技", symbol="300001", industry="")
        if new_md and new_md.strip():
            st.session_state["demo_md"] = new_md.strip()
        st.toast("已按批注修订并刷新研报", icon="✅")
    except Exception as e:
        st.error(f"调用 revise_batch 失败：{e}")
    st.rerun()
