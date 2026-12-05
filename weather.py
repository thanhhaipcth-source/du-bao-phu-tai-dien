"""
LẤY DỮ LIỆU THỜI TIẾT TỰ ĐỘNG TỪ OPEN-METEO  (miễn phí, KHÔNG cần API key)
============================================================================
Phục vụ mô hình dự báo phụ tải: nhiệt độ (max/min/TB) và mưa (lượng mưa, số giờ mưa)
là hai yếu tố ảnh hưởng mạnh tới sử dụng điện, đặc biệt:
  - Nắng nóng => chạy điều hòa, thiết bị làm mát => tăng phụ tải sinh hoạt.
  - Mưa     => nhà máy khai thác đá, chế biến gỗ keo… nghỉ việc => giảm phụ tải sản xuất.

Các chỉ số theo tháng thu được:
  t_max  : nhiệt độ cao nhất tháng (°C)
  t_min  : nhiệt độ thấp nhất tháng (°C)
  t_tb   : nhiệt độ trung bình tháng (°C)
  gio_nang: tổng số giờ nắng trong tháng (h)
  luong_mua: tổng lượng mưa tháng (mm)
  gio_mua  : tổng số giờ mưa trong tháng (h)

Cách ước lượng tháng N+1 (tháng chưa xảy ra):
  - Những ngày nằm trong tầm dự báo 16 ngày   -> dùng số liệu DỰ BÁO
  - Những ngày còn lại của tháng               -> dùng KHÍ HẬU TRUNG BÌNH nhiều năm
    cùng tháng (trung bình các năm gần nhất).
"""

from __future__ import annotations

import calendar
import json
import urllib.parse
import urllib.request
from datetime import date, timedelta

import pandas as pd

API_LICHSU = "https://archive-api.open-meteo.com/v1/archive"
API_DUBAO = "https://api.open-meteo.com/v1/forecast"
API_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
TZ = "Asia/Bangkok"

# Toạ độ mặc định — Thường Xuân, Thanh Hóa
TOA_DO_MAC_DINH = {"lat": 19.90294, "lon": 105.34723, "ten": "Thường Xuân, Thanh Hóa"}

COT_HANG_NGAY = ["temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
                 "sunshine_duration", "precipitation_sum", "precipitation_hours"]
DOI_TEN = {"temperature_2m_max": "t_max", "temperature_2m_min": "t_min",
           "temperature_2m_mean": "t_tb", "sunshine_duration": "gio_nang",
           "precipitation_sum": "luong_mua", "precipitation_hours": "gio_mua"}


def _get(url: str, params: dict, timeout: int = 40) -> dict:
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": "du-bao-phu-tai/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def tim_toa_do(ten_dia_ban: str) -> dict | None:
    """Tìm toạ độ theo tên địa bàn (dùng Open-Meteo Geocoding)."""
    try:
        d = _get(API_GEOCODE, {"name": ten_dia_ban, "count": 5, "language": "vi", "format": "json"})
        for r in d.get("results", []):
            if (r.get("country") or "").lower().startswith("việt") or r.get("country_code") == "VN":
                return {"lat": r["latitude"], "lon": r["longitude"],
                        "ten": f"{r['name']}, {r.get('admin1','')}".strip(", ")}
        rs = d.get("results") or []
        if rs:
            r = rs[0]
            return {"lat": r["latitude"], "lon": r["longitude"], "ten": r.get("name", ten_dia_ban)}
    except Exception:
        pass
    return None


def _gop_thang(daily: dict) -> pd.DataFrame:
    """Chuyển dữ liệu theo ngày thành bảng tổng hợp theo tháng."""
    if not daily or "time" not in daily:
        return pd.DataFrame()
    df = pd.DataFrame({"ngay": pd.to_datetime(daily["time"])})
    for k in COT_HANG_NGAY:
        if k in daily:
            df[k] = pd.to_numeric(pd.Series(daily[k]), errors="coerce")
    if "sunshine_duration" in df:
        df["sunshine_duration"] = df["sunshine_duration"] / 3600.0   # giây -> giờ
    df["nam"] = df["ngay"].dt.year
    df["thang"] = df["ngay"].dt.month
    g = df.groupby(["nam", "thang"]).agg(
        t_max=("temperature_2m_max", "max"),
        t_min=("temperature_2m_min", "min"),
        t_tb=("temperature_2m_mean", "mean"),
        gio_nang=("sunshine_duration", "sum"),
        luong_mua=("precipitation_sum", "sum"),
        gio_mua=("precipitation_hours", "sum"),
        so_ngay=("ngay", "count"),
    ).reset_index()
    for c in ("t_max", "t_min", "t_tb", "gio_nang", "luong_mua", "gio_mua"):
        g[c] = g[c].round(2)
    return g


def _ngay_hop_le(nam: int, thang: int, ngay: int) -> str:
    """Trả về ngày hợp lệ (không vượt số ngày của tháng)."""
    cuoi = calendar.monthrange(nam, thang)[1]
    return f"{nam}-{thang:02d}-{min(ngay, cuoi):02d}"


def lich_su(nam_tu: int, nam_den: int, lat: float = None, lon: float = None,
            thang_den: int = 12) -> pd.DataFrame:
    """Số liệu THỰC TẾ đã xảy ra, tổng hợp theo tháng.

    Lưu ý: kho ERA5 cập nhật chậm ~6 ngày, nên ngày kết thúc bị lùi lại cho an toàn.
    """
    lat = lat or TOA_DO_MAC_DINH["lat"]
    lon = lon or TOA_DO_MAC_DINH["lon"]
    ngay_kt = date.today() - timedelta(days=6)
    end_date = _ngay_hop_le(nam_den, thang_den, calendar.monthrange(nam_den, thang_den)[1])
    if (nam_den, thang_den) >= (ngay_kt.year, ngay_kt.month):
        end_date = min(end_date, ngay_kt.isoformat())
    d = _get(API_LICHSU, {
        "latitude": lat, "longitude": lon,
        "start_date": _ngay_hop_le(nam_tu, 1, 1), "end_date": end_date,
        "daily": ",".join(COT_HANG_NGAY), "timezone": TZ})
    return _gop_thang(d.get("daily", {}))


def du_bao_ngay(lat: float = None, lon: float = None, so_ngay: int = 16) -> pd.DataFrame:
    """Dự báo theo NGÀY trong 16 ngày tới."""
    lat = lat or TOA_DO_MAC_DINH["lat"]
    lon = lon or TOA_DO_MAC_DINH["lon"]
    d = _get(API_DUBAO, {
        "latitude": lat, "longitude": lon, "daily": ",".join(COT_HANG_NGAY),
        "forecast_days": max(1, min(16, so_ngay)), "timezone": TZ})
    dl = d.get("daily", {})
    if "time" not in dl:
        return pd.DataFrame()
    df = pd.DataFrame({"ngay": pd.to_datetime(dl["time"])})
    for k in COT_HANG_NGAY:
        df[k] = pd.to_numeric(pd.Series(dl.get(k, [None] * len(df))), errors="coerce")
    df["sunshine_duration"] = df["sunshine_duration"] / 3600.0
    return df.rename(columns=DOI_TEN)


def _khi_hau_thang(nam: int, thang: int, so_nam: int = 10,
                   lat: float = None, lon: float = None) -> dict:
    """Khí hậu trung bình nhiều năm cho một tháng cụ thể (để bù phần chưa dự báo được)."""
    lat = lat or TOA_DO_MAC_DINH["lat"]
    lon = lon or TOA_DO_MAC_DINH["lon"]
    d = _get(API_LICHSU, {
        "latitude": lat, "longitude": lon,
        "start_date": _ngay_hop_le(nam - so_nam, thang, 1), "end_date": _ngay_hop_le(nam - 1, thang, 28),
        "daily": ",".join(COT_HANG_NGAY), "timezone": TZ})
    g = _gop_thang(d.get("daily", {}))
    # BẮT BUỘC: chỉ lấy đúng tháng cần tính (khoảng thời gian trả về gồm MỌI tháng)
    g = g[g.thang == thang]
    if g.empty:
        return {}
    # QUAN TRỌNG: dùng TRUNG BÌNH các giá trị tháng của nhiều năm (giá trị điển hình),
    # KHÔNG dùng cực trị nhiều năm — nếu không sẽ ra nhiệt độ vô lý (vd 40,7°C cho tháng 12).
    return {
        "t_max": float(g.t_max.mean()), "t_min": float(g.t_min.mean()), "t_tb": float(g.t_tb.mean()),
        "gio_nang": float(g.gio_nang.mean()), "luong_mua": float(g.luong_mua.mean()),
        "gio_mua": float(g.gio_mua.mean()),
        # đã lọc 1 tháng/năm => mỗi dòng là 1 năm
        "so_nam_tham_chieu": int(len(g)),
    }


def uoc_luong_thang(nam: int, thang: int, lat: float = None, lon: float = None) -> dict:
    """Ước lượng các chỉ số thời tiết của THÁNG N+1 (tháng chưa xảy ra).

    Ghép: những ngày nằm trong tầm dự báo 16 ngày dùng số DỰ BÁO,
          những ngày còn lại dùng KHÍ HẬU TRUNG BÌNH cùng tháng.
    Trả về dict các chỉ số theo tháng + thông tin cách tính.
    """
    lat = lat or TOA_DO_MAC_DINH["lat"]
    lon = lon or TOA_DO_MAC_DINH["lon"]
    fb = du_bao_ngay(lat, lon, 16)
    if fb.empty:
        return {}
    m = fb[(fb.ngay.dt.year == nam) & (fb.ngay.dt.month == thang)]
    so_ngay_trong_thang = pd.Period(f"{nam}-{thang:02d}", freq="M").days_in_month
    khi_hau = _khi_hau_thang(nam, thang, 10, lat, lon) or {}

    n_db = len(m)
    n_clim = max(0, so_ngay_trong_thang - n_db)
    if n_db == 0 or not khi_hau:
        # hoàn toàn dùng khí hậu trung bình
        return {**khi_hau, "ngay_du_bao": 0, "ngay_khi_hau": so_ngay_trong_thang,
                "nguon": "Khí hậu trung bình nhiều năm"}

    def gop(cot, kieu):
        v_db = m[cot].agg(kieu) if kieu in ("max", "min", "mean") else m[cot].sum()
        v_clim = khi_hau.get(cot, 0) * n_clim / max(so_ngay_trong_thang, 1)
        if kieu == "mean":
            return (float(m[cot].mean()) * n_db + float(khi_hau.get(cot, 0)) * n_clim) / so_ngay_trong_thang
        if kieu == "max":
            return float(max(float(m[cot].max()), float(khi_hau.get(cot, 0))))
        if kieu == "min":
            return float(min(float(m[cot].min()), float(khi_hau.get(cot, 999))))
        return float(v_db + v_clim)

    kq = {
        "t_max": round(gop("t_max", "max"), 2),
        "t_min": round(gop("t_min", "min"), 2),
        "t_tb": round(gop("t_tb", "mean"), 2),
        "gio_nang": round(gop("gio_nang", "sum"), 1),
        "luong_mua": round(gop("luong_mua", "sum"), 1),
        "gio_mua": round(gop("gio_mua", "sum"), 1),
        "ngay_du_bao": n_db,
        "ngay_khi_hau": n_clim,
        "nguon": (f"{n_db} ngày đầu dùng dự báo 16 ngày + {n_clim} ngày còn lại dùng "
                  f"khí hậu trung bình {khi_hau.get('so_nam_tham_chieu','?')} năm"),
    }
    return kq


def thang_tiep_theo(nam: int, thang: int) -> tuple:
    """Trả về (năm, tháng) của tháng kế tiếp."""
    return (nam + 1, 1) if thang == 12 else (nam, thang + 1)
