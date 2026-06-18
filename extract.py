# -*- coding: utf-8 -*-
"""从上传的会议纪要文件里抽取纯文本。支持 .docx / .pdf / .txt。

供 Streamlit 前端调用：传入 st 的 UploadedFile（含 .name 和字节内容）。
"""
import io

from docx import Document
from pypdf import PdfReader


def _from_docx(bio: io.BytesIO) -> str:
    doc = Document(bio)
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    # 纪要里常有表格（参会人/议程），一并抽出
    for tbl in doc.tables:
        for row in tbl.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _from_pdf(bio: io.BytesIO) -> str:
    reader = PdfReader(bio)
    return "\n".join((page.extract_text() or "") for page in reader.pages).strip()


def extract_text(uploaded_file) -> str:
    """uploaded_file: streamlit UploadedFile（或任何有 .name 和 .read() 的对象）。"""
    name = (uploaded_file.name or "").lower()
    try:
        uploaded_file.seek(0)  # 防止 Streamlit 多次 rerun 时流已被读到末尾
    except Exception:
        pass
    bio = io.BytesIO(uploaded_file.read())
    if name.endswith(".docx"):
        return _from_docx(bio)
    if name.endswith(".pdf"):
        return _from_pdf(bio)
    if name.endswith(".txt"):
        return bio.getvalue().decode("utf-8", errors="ignore")
    raise ValueError("仅支持 .docx / .pdf / .txt")
