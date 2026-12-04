"""
THỐNG KÊ HỒI QUY ĐA BIẾN THEO HƯỚNG DẪN EVNNPC
================================================
Cài đặt mô hình:  Yi = β0 + β1*X1i + ... + βk*Xki + Ui

Tự tính TOÀN BỘ bảng kết quả như Excel Data Analysis > Regression:
  - Regression Statistics: Multiple R, R², Adjusted R², Standard Error, Observations
  - ANOVA: df, SS, MS, F, Significance F  (kiểm định H0: β1=...=βk=0)
  - Coefficients: Coefficient, Standard Error, t Stat, P-value, khoảng tin cậy 95%

KHÔNG cần scipy/statsmodels — tự cài hàm beta bất toàn để tính p-value
(đã kiểm chứng khớp với số liệu công bố trong tài liệu EVNNPC).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# ══════════════════════════════════════════════ 1. Phân phối xác suất
_EPS = 3.0e-12
_FPMIN = 1.0e-300


def _betacf(a: float, b: float, x: float) -> float:
    """Phân số liên tục cho hàm beta bất toàn (Numerical Recipes)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < _EPS:
            break
    return h


def betai(a: float, b: float, x: float) -> float:
    """Hàm beta bất toàn đã chuẩn hoá I_x(a,b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = np.exp(
        _ln_gamma(a + b) - _ln_gamma(a) - _ln_gamma(b)
        + a * np.log(x) + b * np.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _ln_gamma(x: float) -> float:
    """log Γ(x) — xấp xỉ Lanczos (đủ chính xác cho thống kê)."""
    g = [676.5203681218851, -1259.1392167224028, 771.32342877765313,
         -176.61502916214059, 12.507343278686905, -0.13857109526572012,
         9.9843695780195716e-6, 1.5056327351493116e-7]
    if x < 0.5:
        return float(np.log(np.pi / np.sin(np.pi * x)) - _ln_gamma(1.0 - x))
    x -= 1.0
    a = 0.99999999999980993
    t = x + 7.5
    for i, gi in enumerate(g):
        a += gi / (x + i + 1)
    return float(0.5 * np.log(2 * np.pi) + (x + 0.5) * np.log(t) - t + np.log(a))


def p_value_t(t: float, df: int) -> float:
    """P-value hai phía của kiểm định t với bậc tự do df."""
    if df <= 0:
        return float("nan")
    t = abs(float(t))
    if not np.isfinite(t):
        return 0.0
    return float(betai(df / 2.0, 0.5, df / (df + t * t)))


def p_value_F(F: float, df1: int, df2: int) -> float:
    """Significance F = P(F > F_quan_sát) với (df1, df2)."""
    if df1 <= 0 or df2 <= 0:
        return float("nan")
    F = float(F)
    if not np.isfinite(F) or F <= 0:
        return 1.0
    return float(betai(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * F)))


def t_critical(df: int, alpha: float = 0.05) -> float:
    """Giá trị t tới hạn hai phía (mặc định 95%)."""
    if df <= 0:
        return float("nan")
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if p_value_t(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ══════════════════════════════════════════════ 2. Hồi quy đa biến
def hoi_quy_da_bien(X, y, ten_bien=None, alpha: float = 0.05) -> dict:
    """Chạy hồi quy bình phương nhỏ nhất (OLS).

    X      : mảng (n, k) các biến độc lập
    y      : mảng (n,) biến phụ thuộc
    ten_bien: danh sách tên k biến độc lập
    Trả về dict gồm bảng Regression Statistics, ANOVA, Coefficients.
    """
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float).ravel()
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    n, k = X.shape
    if ten_bien is None:
        ten_bien = [f"X{i+1}" for i in range(k)]
    if n < k + 2:
        raise ValueError(f"Cần tối thiểu {k+2} kỳ quan sát, hiện có {n}.")

    # thiết kế ma trận có hệ số chặn
    A = np.column_stack([np.ones(n), X])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    y_hat = A @ beta
    resid = y - y_hat

    # bậc tự do
    df_model = k
    df_resid = n - k - 1
    if df_resid <= 0:
        raise ValueError("Số kỳ quan sát quá ít so với số biến.")

    ss_total = float(np.sum((y - y.mean()) ** 2))
    ss_resid = float(np.sum(resid ** 2))
    ss_model = ss_total - ss_resid
    ms_model = ss_model / df_model
    ms_resid = ss_resid / df_resid
    F = ms_model / ms_resid if ms_resid > 0 else float("inf")
    sigF = p_value_F(F, df_model, df_resid)

    r2 = 1.0 - ss_resid / ss_total if ss_total > 0 else 0.0
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / df_resid if df_resid > 0 else float("nan")
    mult_r = float(np.sqrt(max(r2, 0.0)))
    se_model = float(np.sqrt(ms_resid))

    # sai số chuẩn của từng hệ số
    try:
        xtx_inv = np.linalg.inv(A.T @ A)
        cov = xtx_inv * ms_resid
        se_beta = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        xtx_inv = np.full((k + 1, k + 1), np.nan)
        cov = np.full((k + 1, k + 1), np.nan)
        se_beta = np.full(k + 1, np.nan)

    tcrit = t_critical(df_resid, alpha)
    rows = []
    for i, name in enumerate(["Intercept (β0)"] + list(ten_bien)):
        b = float(beta[i])
        se = float(se_beta[i]) if i < len(se_beta) else float("nan")
        with np.errstate(divide="ignore", invalid="ignore"):
            tstat = b / se if se else float("nan")
        p = p_value_t(tstat, df_resid)
        rows.append({
            "Hệ số": name,
            "Coefficient": b,
            "Std Error": se,
            "t Stat": float(tstat) if np.isfinite(tstat) else float("nan"),
            "P-value": p,
            f"Cận dưới {int((1-alpha)*100)}%": b - tcrit * se,
            f"Cận trên {int((1-alpha)*100)}%": b + tcrit * se,
            "Ý nghĩa": ("Có ý nghĩa (P < 0.05)" if p < 0.05 else "Không có ý nghĩa (P ≥ 0.05)"),
        })

    return {
        "n": n, "k": k, "df_model": df_model, "df_resid": df_resid,
        "ten_bien": list(ten_bien),
        "beta": beta.tolist(),
        "regression_statistics": {
            "Multiple R": mult_r,
            "R Square": r2,
            "Adjusted R Square": adj_r2,
            "Standard Error": se_model,
            "Observations": n,
        },
        "anova": {
            "df": [df_model, df_resid, n - 1],
            "SS": [ss_model, ss_resid, ss_total],
            "MS": [ms_model, ms_resid, None],
            "F": F,
            "Significance F": sigF,
        },
        "coefficients": rows,
        "coeff_df": pd.DataFrame(rows),
        "y_hat": y_hat,
        "resid": resid,
        "alpha": alpha,
        "xtx_inv": xtx_inv,
        "ms_resid": ms_resid,
    }


def phuong_trinh(m: dict) -> str:
    """Sinh chuỗi phương trình hồi quy, ví dụ:
    Y = -895.65 + 0.00602*GDP + 0.00725*KH
    """
    parts = [f"{m['beta'][0]:,.4f}"]
    for name, b in zip(m["ten_bien"], m["beta"][1:]):
        parts.append(f"{'+' if b >= 0 else '-'} {abs(b):,.5f}*{name}")
    return "Y_dự_báo = " + " ".join(parts)


def du_bao(m: dict, x_moi) -> float:
    """Tính Y dự báo khi biết giá trị các biến độc lập của kỳ tới."""
    x = np.asarray(x_moi, dtype=float).ravel()
    if len(x) != m["k"]:
        raise ValueError(f"Cần {m['k']} giá trị X, nhận được {len(x)}.")
    return float(m["beta"][0] + np.dot(m["beta"][1:], x))


def mape(m: dict) -> float:
    """MAPE của mô hình trên chính chuỗi dữ liệu đã dùng để ước lượng (%)."""
    y = m["y_hat"] + m["resid"]
    ok = y != 0
    if not ok.any():
        return float("nan")
    return float(np.mean(np.abs(m["resid"][ok] / y[ok])) * 100)


# ══════════════════════════════════════════════ 3. Phương pháp đối chứng
def he_so_dan_hoi(y, x) -> dict:
    """Hệ số đàn hồi E = (%ΔY) / (%ΔX) — trung bình các kỳ."""
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    n = min(len(y), len(x))
    y, x = y[-n:], x[-n:]
    es = []
    for i in range(1, n):
        dy = (y[i] - y[i-1]) / y[i-1] if y[i-1] else 0
        dx = (x[i] - x[i-1]) / x[i-1] if x[i-1] else 0
        if dx:
            es.append(dy / dx)
    return {"E_trung_binh": float(np.mean(es)) if es else float("nan"),
            "so_ky_tinh": len(es)}


def ngoai_suy_ham_mu(y, so_ky: int = 1) -> list:
    """Ngoại suy hàm mũ y = a*exp(b*t) — kéo dài xu thế tăng trưởng %."""
    y = np.asarray(y, dtype=float)
    t = np.arange(1, len(y) + 1)
    ok = y > 0
    if ok.sum() < 2:
        return [float(y[-1])] * so_ky
    b, lna = np.polyfit(t[ok], np.log(y[ok]), 1)
    return [float(np.exp(lna + b * (len(y) + i))) for i in range(1, so_ky + 1)]


def du_bao_kem_khoang_tin_cay(m: dict, x_moi, alpha: float = None) -> dict:
    """Dự báo Y cho kỳ tới KÈM khoảng tin cậy (dải sai số) cho một giá trị dự báo mới.

    Khoảng:  Ŷ ± t(α/2, df) * SE * sqrt(1 + x'(X'X)^-1 x)
    """
    alpha = alpha or m.get("alpha", 0.05)
    x = np.asarray(x_moi, dtype=float).ravel()
    xa = np.concatenate([[1.0], x])
    y_db = float(xa @ np.asarray(m["beta"]))
    xtx_inv = np.asarray(m["xtx_inv"], dtype=float)
    ms = float(m["ms_resid"])
    var_extra = ms * float(xa @ xtx_inv @ xa)
    se_pred = float(np.sqrt(ms + var_extra))
    tc = t_critical(m["df_resid"], alpha)
    return {
        "Y_du_bao": y_db,
        "sai_so_chuan_du_bao": se_pred,
        "can_duoi": y_db - tc * se_pred,
        "can_tren": y_db + tc * se_pred,
        "do_tin_cay": 1 - alpha,
        "t_toi_han": tc,
    }


def kiem_soat_sai_so(du_bao: float, thuc_te: float, nguong: float = 1.5) -> dict:
    """Kiểm soát sai số theo quy định EVNNPC (dải cho phép ±1,5%)."""
    if thuc_te in (0, None):
        return {"sai_so_%": float("nan"), "dat": None, "nguong": nguong,
                "ket_luan": "Chưa có số liệu thực tế để đối chiếu."}
    ss = abs(du_bao - thuc_te) / abs(thuc_te) * 100
    dat = ss <= nguong
    return {
        "sai_so_%": ss, "dat": dat, "nguong": nguong,
        "ket_luan": (f"ĐẠT — sai số {ss:.2f}% nằm trong dải ±{nguong}%"
                     if dat else
                     f"KHÔNG ĐẠT — sai số {ss:.2f}% vượt dải ±{nguong}%, phải giải trình nguyên nhân"),
    }
