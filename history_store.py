# -*- coding: utf-8 -*-
"""历史研报存储：把每次生成的研报（markdown + 元信息）落盘，供侧边栏回看。
一份研报存成 history/<id>.json，含正文 md；Word 可按需用 md 重新渲染（不必存二进制）。"""
import glob
import json
import os
import time

HISTORY_DIR = "history"


def save(company: str, symbol: str, industry: str, md: str) -> str:
    os.makedirs(HISTORY_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    rid = f"{ts}_{symbol or 'na'}"
    rec = {"id": rid, "ts": ts, "company": company, "symbol": symbol,
           "industry": industry, "md": md,
           "title": f"{company or '研报'}（{symbol}）",
           "time_label": time.strftime("%m-%d %H:%M")}
    json.dump(rec, open(os.path.join(HISTORY_DIR, rid + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return rid


def list_all() -> list:
    if not os.path.isdir(HISTORY_DIR):
        return []
    recs = []
    for p in glob.glob(os.path.join(HISTORY_DIR, "*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
            recs.append({k: d.get(k) for k in
                         ("id", "ts", "company", "symbol", "industry", "title", "time_label")})
        except Exception:
            pass
    return sorted(recs, key=lambda r: r.get("ts", ""), reverse=True)


def load(rid: str):
    p = os.path.join(HISTORY_DIR, rid + ".json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def update_md(rid: str, md: str):
    rec = load(rid)
    if rec:
        rec["md"] = md
        json.dump(rec, open(os.path.join(HISTORY_DIR, rid + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)


def delete(rid: str):
    p = os.path.join(HISTORY_DIR, rid + ".json")
    if os.path.exists(p):
        os.remove(p)
