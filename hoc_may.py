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
