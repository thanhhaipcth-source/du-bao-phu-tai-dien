"""
HỆ THỐNG NHẬP SỐ LIỆU & DỰ BÁO PHỤ TẢI ĐIỆN THEO TRẠM BIẾN ÁP
=================================================================
Chạy:  streamlit run du_bao_phu_tai.py

ĐIỂM KHÁC BIỆT so với bản cũ (đã khắc phục lỗi "không lưu được số liệu"):
  - Dữ liệu lưu trong CSDL SQLite (file phu_tai.db) nằm CÙNG THƯ MỤC chạy app
    => tắt máy, mở lại, đổi code đều KHÔNG mất số liệu.
  - Mọi thao tác Ghi/Sửa/Xóa đều trả về thông báo THÀNH CÔNG (xanh) hoặc
    LỖI (đỏ) rõ ràng - không còn "bấm nút mà im lặng".
  - Có sẵn nút SAO LƯU / PHỤC HỒI để chuyển dữ liệu sang máy khác.
  - Không phụ thuộc dịch vụ ngoài: chạy được cả khi mất mạng.

Đơn vị số liệu: sản lượng điện năng (kWh) và/hoặc công suất cực đại (kW)
theo từng tháng của từng trạm biến áp.
"""

from __future__ import annotations

import io
import math
import os
import sqlite3
from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

# ══════════════════════════════════════════════════════════════════════════
# 1. TẦNG DỮ LIỆU (SQLite) - phần này kiểm thử được độc lập
# ══════════════════════════════════════════════════════════════════════════
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phu_tai.db")


def connect(path: str = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(path: str = None) -> None:
    con = connect(path)
    with con:
        con.execute("""CREATE TABLE IF NOT EXISTS tram (
            ma_tram     TEXT PRIMARY KEY,
            ten_tram    TEXT NOT NULL,
            dia_ban     TEXT,
            loai_phu_tai TEXT,
            ghi_chu     TEXT,
            updated_at  TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS so_lieu (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_tram   TEXT NOT NULL,
            nam       INTEGER NOT NULL,
            thang     INTEGER NOT NULL,
            san_luong_kwh REAL,
            p_max_kw      REAL,
            ghi_chu   TEXT,
            updated_at TEXT,
            UNIQUE(ma_tram, nam, thang),
            FOREIGN KEY (ma_tram) REFERENCES tram(ma_tram) ON DELETE CASCADE)""")
    con.close()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def them_tram(ma, ten, dia_ban="", loai="", ghi_chu="", path=None):
    """Trả về (ok, thông báo)."""
    ma, ten = (ma or "").strip(), (ten or "").strip()
    if not ma:
        return False, "Chưa nhập Mã trạm."
    if not ten:
        return False, "Chưa nhập Tên trạm."
    con = connect(path)
    try:
        with con:
            con.execute("""INSERT INTO tram(ma_tram,ten_tram,dia_ban,loai_phu_tai,ghi_chu,updated_at)
                           VALUES(?,?,?,?,?,?)
                           ON CONFLICT(ma_tram) DO UPDATE SET
                             ten_tram=excluded.ten_tram, dia_ban=excluded.dia_ban,
                             loai_phu_tai=excluded.loai_phu_tai, ghi_chu=excluded.ghi_chu,
                             updated_at=excluded.updated_at""",
                        (ma, ten, dia_ban, loai, ghi_chu, _now()))
        return True, f"Đã lưu trạm '{ma} - {ten}'."
    except Exception as e:
        return False, f"LỖI khi lưu trạm: {e}"
    finally:
        con.close()


def xoa_tram(ma, path=None):
    con = connect(path)
    try:
        with con:
            con.execute("DELETE FROM tram WHERE ma_tram=?", (ma,))
        return True, f"Đã xóa trạm '{ma}' và toàn bộ số liệu của trạm."
    except Exception as e:
        return False, f"LỖI khi xóa: {e}"
    finally:
        con.close()


def luu_so_lieu(records, path=None):
    """records: list các dict {ma_tram, nam, thang, san_luong_kwh, p_max_kw, ghi_chu}.
    Trả về (ok, thông báo, số dòng đã ghi)."""
    ok_n, loi = 0, []
    con = connect(path)
    try:
        with con:
            for r in records:
                try:
                    con.execute("""INSERT INTO so_lieu(ma_tram,nam,thang,san_luong_kwh,p_max_kw,ghi_chu,updated_at)
                                   VALUES(?,?,?,?,?,?,?)
                                   ON CONFLICT(ma_tram,nam,thang) DO UPDATE SET
                                     san_luong_kwh=excluded.san_luong_kwh,
                                     p_max_kw=excluded.p_max_kw,
                                     ghi_chu=excluded.ghi_chu,
                                     updated_at=excluded.updated_at""",
                                (r["ma_tram"], int(r["nam"]), int(r["thang"]),
                                 r.get("san_luong_kwh"), r.get("p_max_kw"),
                                 r.get("ghi_chu", ""), _now()))
                    ok_n += 1
                except Exception as e:
                    loi.append(f"{r.get('ma_tram')} {r.get('thang')}/{r.get('nam')}: {e}")
        if ok_n and not loi:
            return True, f"Đã lưu {ok_n} dòng số liệu.", ok_n
        if ok_n and loi:
            return True, f"Đã lưu {ok_n} dòng, {len(loi)} dòng lỗi: " + "; ".join(loi[:3]), ok_n
        return False, "Không lưu được dòng nào. " + "; ".join(loi[:3]), 0
    finally:
        con.close()


def xoa_so_lieu(ids, path=None):
    con = connect(path)
    try:
        with con:
            con.executemany("DELETE FROM so_lieu WHERE id=?", [(i,) for i in ids])
        return True, f"Đã xóa {len(ids)} dòng số liệu."
    except Exception as e:
        return False, f"LỖI khi xóa: {e}"
    finally:
        con.close()


def doc_tram(path=None) -> pd.DataFrame:
    con = connect(path)
    try:
        return pd.read_sql_query("SELECT * FROM tram ORDER BY ma_tram", con)
    finally:
        con.close()


def doc_so_lieu(path=None) -> pd.DataFrame:
    con = connect(path)
    try:
        return pd.read_sql_query("""SELECT s.*, t.ten_tram, t.dia_ban
                                    FROM so_lieu s LEFT JOIN tram t ON t.ma_tram=s.ma_tram
                                    ORDER BY s.ma_tram, s.nam, s.thang""", con)
    finally:
        con.close()


# ══════════════════════════════════════════════════════════════════════════
# 2. TẦNG DỰ BÁO - 4 phương pháp, kiểm thử độc lập
# ══════════════════════════════════════════════════════════════════════════
def _chuan_hoa(df: pd.DataFrame, cot_gia_tri: str) -> pd.DataFrame:
    """df phải có cột nam, thang và cột giá trị. Trả về df đã sắp xếp + t liên tục."""
    d = df[["nam", "thang", cot_gia_tri]].dropna().copy()
    d = d.sort_values(["nam", "thang"]).reset_index(drop=True)
    d["t"] = range(1, len(d) + 1)
    return d


def du_bao_tb_dong(d: pd.DataFrame, cot: str, so_thang: int = 3, so_ky: int = 1):
    """Trung bình động `so_thang` tháng gần nhất."""
    y = d[cot].astype(float)
    kq = []
    v = y.tail(so_thang).mean()
    for _ in range(so_ky):
        kq.append(v)
    return kq


def du_bao_hoi_quy(d: pd.DataFrame, cot: str, so_ky: int = 1):
    """Hồi quy tuyến tính theo thời gian: y = a + b*t."""
    x = d["t"].astype(float).values
    y = d[cot].astype(float).values
    if len(x) < 2:
        return [float(y[-1])] * so_ky, {}
    b, a = np.polyfit(x, y, 1)
    t_max = x.max()
    kq = [float(a + b * (t_max + i)) for i in range(1, so_ky + 1)]
    return kq, {"a": float(a), "b": float(b)}


def du_bao_tang_truong(d: pd.DataFrame, cot: str, so_ky: int = 1):
    """Tỷ lệ tăng trưởng bình quân so với cùng kỳ năm trước."""
    dd = d.copy()
    dd["k"] = dd["nam"] * 12 + dd["thang"]
    y = dd.set_index("k")[cot].astype(float)
    rates = []
    for k, v in y.items():
        if (k - 12) in y.index and y[k - 12]:
            rates.append(v / y[k - 12] - 1)
    g = float(np.mean(rates)) if rates else 0.0
    last_k = max(y.index)
    kq = []
    for i in range(1, so_ky + 1):
        k = last_k + i
        if (k - 12) in y.index:
            kq.append(float(y[k - 12] * (1 + g)))
        else:
            kq.append(float(y.iloc[-1] * (1 + g) ** i))
    return kq, {"tang_truong_bq_%": round(g * 100, 2), "so_nam_du_lieu": len(rates)}


def du_bao_mua_vu(d: pd.DataFrame, cot: str, so_ky: int = 1):
    """Hệ số mùa vụ theo tháng (so với trung bình năm) x xu thế."""
    dd = d.copy()
    tb_nam = dd.groupby("nam")[cot].transform("mean")
    dd["hs"] = dd[cot].astype(float) / tb_nam.replace(0, np.nan)
    hs_thang = dd.groupby("thang")["hs"].mean()
    # xu thế: hồi quy trên trung bình từng năm
    tb = dd.groupby("nam")[cot].mean()
    if len(tb) >= 2:
        b, a = np.polyfit(tb.index.astype(float), tb.values.astype(float), 1)
    else:
        b, a = 0.0, float(tb.iloc[-1])
    nam_cuoi = int(dd["nam"].max())
    thang_cuoi = int(dd[dd["nam"] == nam_cuoi]["thang"].max())
    kq = []
    nm, th = nam_cuoi, thang_cuoi
    for _ in range(so_ky):
        th += 1
        if th > 12:
            th, nm = 1, nm + 1
        kq.append(float((a + b * nm) * hs_thang.get(th, 1.0)))
    return kq, {"he_so_mua_vu": {int(k): round(float(v), 3) for k, v in hs_thang.items()}}


def danh_gia(d: pd.DataFrame, cot: str, phuong_phap: str, so_thang=3) -> float:
    """Backtest: dự báo 1 tháng cuối bằng dữ liệu trước đó, trả về MAPE %."""
    if len(d) < 4:
        return float("nan")
    errs = []
    for cut in range(3, len(d)):
        tr = d.iloc[:cut]
        thuc = float(d.iloc[cut][cot])
        try:
            if phuong_phap == "tb_dong":
                db = du_bao_tb_dong(tr, cot, so_thang, 1)[0]
            elif phuong_phap == "hoi_quy":
                db = du_bao_hoi_quy(tr, cot, 1)[0][0]
            elif phuong_phap == "tang_truong":
                db = du_bao_tang_truong(tr, cot, 1)[0][0]
            else:
                db = du_bao_mua_vu(tr, cot, 1)[0][0]
        except Exception:
            continue
        if thuc:
            errs.append(abs(db - thuc) / abs(thuc) * 100)
    return float(np.mean(errs)) if errs else float("nan")


PHUONG_PHAP = {
    "tb_dong": "Trung bình động",
    "hoi_quy": "Hồi quy xu thế",
    "tang_truong": "Tăng trưởng cùng kỳ",
    "mua_vu": "Mùa vụ + xu thế",
}


def du_bao_tram(d: pd.DataFrame, cot: str, phuong_phap: str, so_ky: int,
                so_thang_tb: int = 3) -> pd.DataFrame:
    """Trả về DataFrame các kỳ dự báo tiếp theo (nam, thang, gia_tri_du_bao)."""
    dd = _chuan_hoa(d, cot)
    if dd.empty:
        return pd.DataFrame(columns=["nam", "thang", "gia_tri_du_bao"])
    if phuong_phap == "tb_dong":
        vals = du_bao_tb_dong(dd, cot, so_thang_tb, so_ky)
    elif phuong_phap == "hoi_quy":
        vals = du_bao_hoi_quy(dd, cot, so_ky)[0]
    elif phuong_phap == "tang_truong":
        vals = du_bao_tang_truong(dd, cot, so_ky)[0]
    else:
        vals = du_bao_mua_vu(dd, cot, so_ky)[0]
    nm = int(dd["nam"].max()); th = int(dd[dd["nam"] == nm]["thang"].max())
    rows = []
    for v in vals:
        th += 1
        if th > 12:
            th, nm = 1, nm + 1
        rows.append({"nam": nm, "thang": th, "gia_tri_du_bao": round(float(v), 2)})
    return pd.DataFrame(rows)
