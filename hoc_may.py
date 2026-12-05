"""
MÁY TỰ HỌC — TỰ HIỆU CHỈNH HỆ SỐ PHỤ THUỘC THỜI TIẾT
=====================================================
Cơ chế học (chạy mỗi lần dự báo, tự động):

  1. Lấy số liệu THỜI TIẾT THỰC TẾ của các tháng đã xảy ra (Open-Meteo)
     và ghép với ĐIỆN THƯƠNG PHẨM THỰC TẾ của đơn vị.
  2. Ước lượng lại hồi quy đa biến trên toàn bộ chuỗi (cửa sổ trượt) -> cập nhật hệ số β.
  3. Lưu vào LỊCH SỬ HUẤN LUYỆN (β, R², MAPE) để nhìn thấy sai số giảm dần theo thời gian.
  4. Tính HỆ SỐ HIỆU CHỈNH THEO THÁNG từ phần dư gần nhất
     (mùa nào mô hình hay dự báo lệch thì tự bù lại).
  5. Áp hệ số hiệu chỉnh vào kết quả dự báo tháng N+1.

=> Càng nhiều tháng số liệu thực tế, hệ số càng sát thực tế => sai số càng nhỏ.
"""

from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

import regression as R

# Biến thời tiết có thể đưa vào mô hình
BIEN_THOI_TIET = {
    "t_tb": "Nhiệt độ trung bình (°C)",
    "t_max": "Nhiệt độ cao nhất (°C)",
    "t_min": "Nhiệt độ thấp nhất (°C)",
    "gio_nang": "Số giờ nắng (h)",
    "luong_mua": "Tổng lượng mưa (mm)",
    "gio_mua": "Số giờ mưa (h)",
    "t_max_35": "Số ngày nắng nóng > 35°C (ước tính)",
}
BIEN_MAC_DINH = ["t_tb", "t_max", "gio_nang", "gio_mua"]


def ghep_du_lieu(y_thang: pd.DataFrame, thoi_tiet: pd.DataFrame, bien: list) -> pd.DataFrame:
    """Ghép chuỗi Y theo tháng với các biến thời tiết theo tháng.

    y_thang: DataFrame có cột nam, thang, Y
    thoi_tiet: DataFrame có cột nam, thang và các cột biến thời tiết (tiền tố tt_/db_)
    """
    w = thoi_tiet.copy()
    # ưu tiên số THỰC TẾ (tt_), thiếu thì lấy DỰ BÁO/ước lượng (db_)
    for b in ["t_max", "t_min", "t_tb", "gio_nang", "luong_mua", "gio_mua"]:
        cot_tt, cot_db = f"tt_{b}", f"db_{b}"
        if cot_tt in w.columns:
            w[b] = w[cot_tt] if cot_db not in w.columns else w[cot_tt].fillna(w[cot_db])
        elif cot_db in w.columns:
            w[b] = w[cot_db]
    if "t_max" in w.columns:
        w["t_max_35"] = np.maximum(0.0, (w["t_max"] - 30.0) / 5.0 * 30.0)  # ≈ số ngày nóng/năm quy đổi
    w = w[["nam", "thang"] + [b for b in bien if b in w.columns]]
    hop = y_thang.merge(w, on=["nam", "thang"], how="inner")
    return hop.sort_values(["nam", "thang"]).reset_index(drop=True)


def huan_luyen(hop: pd.DataFrame, bien: list, alpha: float = 0.05) -> dict:
    """Ước lượng lại mô hình trên toàn bộ chuỗi dữ liệu thực tế hiện có."""
    h = hop.dropna(subset=["Y"] + list(bien))
    if len(h) < len(bien) + 2:
        raise ValueError(f"Chưa đủ số liệu: có {len(h)} kỳ, cần ≥ {len(bien)+2}.")
    m = R.hoi_quy_da_bien(h[list(bien)].values, h["Y"].values,
                          [BIEN_THOI_TIET.get(b, b) for b in bien], alpha=alpha)
    m["hop"] = h
    m["bien"] = list(bien)
    return m


def he_so_hieu_chinh_theo_thang(hop: pd.DataFrame, resid: np.ndarray,
                                so_ky_gan_nhat: int = 36) -> dict:
    """Học hệ số hiệu chỉnh theo THÁNG từ phần dư các kỳ gần đây.

    Ví dụ mô hình hay dự báo THẤP vào tháng 6 (mùa nóng) => hệ số tháng 6 > 1.
    Chỉ học khi có đủ số kỳ cho tháng đó, ngược lại trả về 1.0 (không hiệu chỉnh).
    """
    d = hop.copy()
    d["resid"] = resid
    y_hat = d["Y"] - d["resid"]
    d["ti_le"] = np.where(y_hat > 0, d["Y"] / y_hat.replace(0, np.nan), np.nan)
    d = d.tail(so_ky_gan_nhat)
    hs, so_ky = {}, {}
    for th in range(1, 13):
        v = d[(d.thang == th)]["ti_le"].dropna()
        if len(v) >= 2:
            hs[th] = float(np.median(v))
            so_ky[th] = int(len(v))
        else:
            hs[th] = 1.0
            so_ky[th] = int(len(v))
    # giới hạn hệ số trong khoảng hợp lý để tránh méo kết quả
    hs = {k: float(np.clip(v, 0.85, 1.15)) for k, v in hs.items()}
    return {"he_so": hs, "so_ky_hoc": so_ky,
            "ghi_chu": "Hệ số > 1: mô hình hay dự báo THẤP. Hệ số < 1: dự báo CAO."}


def du_bao_thang_toi(m: dict, thoi_tiet_thang_toi: dict, thang: int,
                     hoc: dict = None, bien: list = None) -> dict:
    """Dự báo Y cho tháng N+1 từ số liệu thời tiết DỰ BÁO, có áp hệ số tự học."""
    bien = bien or m["bien"]
    thieu = [b for b in bien if thoi_tiet_thang_toi.get(b) is None]
    if thieu:
        raise ValueError(f"Thiếu số liệu thời tiết cho biến: {', '.join(thieu)}")
    x = [float(thoi_tiet_thang_toi[b]) for b in bien]
    kq = R.du_bao_kem_khoang_tin_cay(m, x)
    he_so = hoc["he_so"].get(thang, 1.0) if hoc else 1.0
    kq["Y_truoc_hieu_chinh"] = kq["Y_du_bao"]
    kq["he_so_tu_hoc"] = he_so
    kq["Y_du_bao"] = kq["Y_du_bao"] * he_so
    kq["can_duoi"] *= he_so
    kq["can_tren"] *= he_so
    kq["thang"] = thang
    kq["x_dung"] = dict(zip(bien, x))
    return kq


def y_theo_thang(sl_df: pd.DataFrame, ma_tram: str = None, loai_loai: list = None,
                 tram_df: pd.DataFrame = None, chi_tieu: str = "san_luong_kwh") -> pd.DataFrame:
    """Gộp sản lượng theo tháng, có thể lọc theo trạm hoặc theo LOẠI PHỤ TẢI."""
    d = sl_df
    if ma_tram:
        d = d[d.ma_tram == ma_tram]
    elif loai_loai and tram_df is not None:
        co = tram_df[tram_df.loai_phu_tai.isin(loai_loai)].ma_tram
        d = d[d.ma_tram.isin(co)]
    g = (d.dropna(subset=[chi_tieu]).groupby(["nam", "thang"], as_index=False)[chi_tieu]
         .sum().rename(columns={chi_tieu: "Y"}))
    return g


def tom_tat_hoc(m: dict, hoc: dict) -> str:
    """Câu mô tả cơ chế tự học bằng tiếng Việt để hiển thị trên giao diện."""
    rs = m["regression_statistics"]
    ss = R.mape(m)
    lines = [
        f"Đã học trên {m['n']} kỳ quan sát thực tế (R² = {rs['R Square']:.4f}, MAPE = {ss:.2f}%).",
        f"Biến sử dụng: {', '.join(BIEN_THOI_TIET.get(b, b) for b in m['bien'])}.",
    ]
    co_hieu_chinh = [f"T{th}: ×{v:.3f}" for th, v in hoc["he_so"].items()
                     if abs(v - 1.0) > 0.001 and hoc["so_ky_hoc"].get(th, 0) >= 2]
    if co_hieu_chinh:
        lines.append("Hệ số tự hiệu chỉnh theo tháng đang áp dụng: " + ", ".join(co_hieu_chinh))
    else:
        lines.append("Chưa đủ số liệu để học hệ số theo tháng — sẽ tự học sau vài tháng nữa.")
    return " ".join(lines)


def luu_lich_su(kho, m: dict, ghi_chu: str = ""):
    """Ghi lịch sử huấn luyện vào kho dữ liệu (để thấy sai số giảm dần)."""
    try:
        return kho.them_lich_su_mo_hinh(
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            m["n"], ", ".join(m["bien"]),
            round(m["regression_statistics"]["R Square"], 6),
            round(R.mape(m), 4),
            json.dumps([round(b, 8) for b in m["beta"]]),
            ghi_chu)
    except Exception as e:
        return False, f"Không lưu được lịch sử: {e}"


# ══════════════════════════════════════════════════════════════════
# MỨC SỐNG — điều chỉnh độ nhạy nhiệt độ cho TBA công cộng phục vụ sinh hoạt
# ══════════════════════════════════════════════════════════════════
def he_so_muc_song(tram_df: pd.DataFrame, ms_df: pd.DataFrame,
                   ma_tram: str = None, loai_loai: list = None,
                   sl_df: pd.DataFrame = None) -> dict:
    """Hệ số mức sống bình quân (đã gia quyền theo sản lượng) cho phạm vi mô hình.

    Gia quyền theo sản lượng: trạm nào chiếm sản lượng lớn thì ảnh hưởng nhiều hơn.
    Nếu chưa có số liệu thì gia quyền theo số trạm.
    """
    if tram_df is None or tram_df.empty or ms_df is None or ms_df.empty:
        return {"he_so": 1.0, "so_tram": 0, "chi_tiet": {}}
    d = tram_df.copy()
    if ma_tram:
        d = d[d.ma_tram == ma_tram]
    elif loai_loai:
        d = d[d.loai_phu_tai.isin(loai_loai)]
    if d.empty:
        return {"he_so": 1.0, "so_tram": 0, "chi_tiet": {}}
    b = dict(zip(ms_df.ma_ms, ms_df.he_so_nhiet))
    d["he_so_nhiet"] = d.get("muc_song", "").map(b).fillna(1.0) if "muc_song" in d.columns else 1.0

    trong_so = None
    if sl_df is not None and not sl_df.empty:
        tb = (sl_df.dropna(subset=["san_luong_kwh"]).groupby("ma_tram")["san_luong_kwh"]
              .mean().to_dict())
        trong_so = d.ma_tram.map(tb)
        if trong_so.isna().all():
            trong_so = None
    if trong_so is None:
        trong_so = pd.Series([1.0] * len(d), index=d.index)
    trong_so = pd.to_numeric(trong_so, errors="coerce").fillna(0.0)
    if trong_so.sum() <= 0:
        trong_so = pd.Series([1.0] * len(d), index=d.index)

    hs = float((d["he_so_nhiet"].astype(float) * trong_so).sum() / trong_so.sum())
    chi_tiet = {r.ma_tram: {"muc_song": getattr(r, "muc_song", "") or "(chưa gán)",
                            "ten_tram": r.ten_tram, "he_so": float(r.he_so_nhiet)}
                for r in d.itertuples()}
    return {"he_so": round(hs, 4), "so_tram": int(len(d)), "chi_tiet": chi_tiet}


def do_nhay_nhiet_theo_muc_song(sl_df: pd.DataFrame, tram_df: pd.DataFrame,
                                tt_df: pd.DataFrame, ms_df: pd.DataFrame,
                                chi_tieu: str = "san_luong_kwh") -> pd.DataFrame:
    """ĐO ĐỘ NHẠY NHIỆT THỰC TẾ của từng nhóm MỨC SỐNG từ dữ liệu quá khứ.

    Với mỗi mức sống: gộp sản lượng các trạm cùng mức sống theo tháng,
    hồi quy Y theo nhiệt độ trung bình và số giờ mưa -> lấy độ dốc β_nhiet.
    Dùng để HIỆU CHỈNH LẠI danh mục mức sống cho sát thực tế.
    """
    if sl_df.empty or tt_df.empty or tram_df.empty or ms_df.empty:
        return pd.DataFrame()
    if "muc_song" not in tram_df.columns:
        return pd.DataFrame()
    w = tt_df.copy()
    for b in ["t_max", "t_min", "t_tb", "gio_nang", "luong_mua", "gio_mua"]:
        ct, cd = f"tt_{b}", f"db_{b}"
        if ct in w.columns:
            w[b] = w[ct] if cd not in w.columns else w[ct].fillna(w[cd])
        elif cd in w.columns:
            w[b] = w[cd]
    co = [c for c in ["t_tb", "gio_mua"] if c in w.columns]
    if not co:
        return pd.DataFrame()
    ra = []
    for r in ms_df.itertuples():
        co_tram = tram_df[tram_df.muc_song == r.ma_ms].ma_tram.tolist()
        if not co_tram:
            ra.append({"Mức sống": r.ten_ms, "Hệ số danh mục": r.he_so_nhiet, "Số trạm": 0,
                       "Số kỳ": 0, "β nhiệt đo được": None, "MAPE %": None,
                       "Đề xuất": "chưa gán trạm"})
            continue
        d = sl_df[sl_df.ma_tram.isin(co_tram)].dropna(subset=[chi_tieu])
        y = (d.groupby(["nam", "thang"], as_index=False)[chi_tieu].sum()
             .rename(columns={chi_tieu: "Y"}))
        hop = H_ghep(y, w, co)
        if len(hop) < len(co) + 2:
            ra.append({"Mức sống": r.ten_ms, "Hệ số danh mục": r.he_so_nhiet, "Số trạm": len(co_tram),
                       "Số kỳ": len(hop), "β nhiệt đo được": None, "MAPE %": None,
                       "Đề xuất": "chưa đủ số liệu"})
            continue
        try:
            m = huan_luyen(hop, co)
            cd = m["coeff_df"]
            b_nhiet = float(cd[cd["Hệ số"].str.contains("Nhiệt")]["Coefficient"].iloc[0])
            mape_v = R.mape(m)
            # đề xuất hệ số tương quan so với nhóm trung bình
            ra.append({"Mức sống": r.ten_ms, "Hệ số danh mục": r.he_so_nhiet, "Số trạm": len(co_tram),
                       "Số kỳ": len(hop), "β nhiệt đo được": round(b_nhiet, 2),
                       "MAPE %": round(mape_v, 2), "Đề xuất": ""})
        except Exception as e:
            ra.append({"Mức sống": r.ten_ms, "Hệ số danh mục": r.he_so_nhiet, "Số trạm": len(co_tram),
                       "Số kỳ": len(hop), "β nhiệt đo được": None, "MAPE %": None,
                       "Đề xuất": f"lỗi: {e}"})
    df = pd.DataFrame(ra)
    # đề xuất hệ số mới = β_nhiet / β_nhiet của nhóm mức sống TB (chuẩn hoá)
    try:
        tb = df["β nhiệt đo được"].dropna()
        if len(tb) >= 2:
            chuan = float(df.loc[df["Mức sống"].str.contains("Trung bình", na=False),
                                 "β nhiệt đo được"].dropna().iloc[0]) if \
                df["Mức sống"].str.contains("Trung bình", na=False).any() else float(tb.mean())
            if chuan:
                df["Đề xuất"] = [f"×{v/chuan:.2f} (nếu chuẩn = {chuan:,.0f})"
                                 if pd.notna(v) and not str(dd).startswith(("chưa", "lỗi"))
                                 else dd
                                 for v, dd in zip(df["β nhiệt đo được"], df["Đề xuất"])]
    except Exception:
        pass
    return df


def H_ghep(y_thang, thoi_tiet, bien):
    """Bản nội bộ của ghep_du_lieu (tránh nhầm tên khi gọi trong module)."""
    return ghep_du_lieu(y_thang, thoi_tiet, bien)
