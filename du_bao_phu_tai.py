"""
HỆ THỐNG NHẬP SỐ LIỆU & DỰ BÁO PHỤ TẢI ĐIỆN NĂNG — BẢN ONLINE NHIỀU NGƯỜI DÙNG
==============================================================================
Chạy trên máy :  streamlit run du_bao_phu_tai.py
Triển khai web:  GitHub -> Streamlit Community Cloud

Tuân thủ Quy trình kinh doanh điện năng EVNNPC.KD/QT.05 (Phần VIII) và
Hướng dẫn phương pháp dự báo thống kê - mô hình toán học:
  • Phân loại khách hàng: Nhóm 1 (≥ 1 triệu kWh/năm) dự báo trực tiếp;
    Nhóm 2 (< 1 triệu kWh/năm) dùng HỒI QUY ĐA BIẾN.
  • Mô hình:  Yi = β0 + β1*X1i + ... + βk*Xki + Ui
  • Xuất đầy đủ: Regression Statistics, ANOVA, Coefficients (t, P-value, CI 95%)
  • Kiểm soát sai số bắt buộc trong dải ± 1,5%.
"""

import hashlib
import inspect
import io
from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

import core_du_bao as C
import data_layer as DL
import regression as R

st.set_page_config(page_title="Dự báo Phụ tải Điện năng", page_icon="⚡", layout="wide")


def _phien_ban_kho() -> str:
    """Băm nội dung data_layer.py làm khoá cache.

    Mục đích: khi triển khai bản mới (data_layer.py thay đổi), khoá cache đổi
    theo => Streamlit LUÔN tạo đối tượng kết nối mới, KHÔNG dùng lại đối tượng
    cũ đã cache (lỗi AttributeError 'doc_bien_ngoai' gặp phải khi nâng cấp).
    """
    try:
        return hashlib.md5(inspect.getsource(DL).encode("utf-8")).hexdigest()[:10]
    except Exception:
        return "v1"


@st.cache_resource(show_spinner="Đang kết nối kho dữ liệu...")
def _kho(phien_ban: str):
    try:
        secrets = st.secrets
    except Exception:
        secrets = None
    return DL.lay_backend(secrets)


kho, che_do = _kho(_phien_ban_kho())
ONLINE = isinstance(kho, DL.SupabaseBackend)

st.title("⚡ NHẬP SỐ LIỆU & DỰ BÁO PHỤ TẢI ĐIỆN NĂNG")
st.caption("Theo EVNNPC.KD/QT.05 • Hồi quy đa biến • Kiểm soát sai số ±1,5% • Nhiều người dùng")

with st.sidebar:
    if ONLINE:
        st.success("🌐 ĐANG CHẠY ONLINE\n\n" + che_do)
    else:
        st.warning("💾 ĐANG CHẠY OFFLINE\n\n" + che_do)
    nguoi_nhap = st.text_input("👤 Người nhập", value="", placeholder="Họ và tên của bạn")
    st.divider()
    tram_df = kho.doc_tram()
    sl_df = kho.doc_so_lieu()
    bn_df = kho.doc_bien_ngoai()
    st.metric("Số trạm", len(tram_df))
    st.metric("Số dòng số liệu", len(sl_df))
    st.metric("Số kỳ biến KT-XH", len(bn_df))
    if not bn_df.empty:
        st.caption(f"Biến KT-XH: {int(bn_df.nam.min())}-T{int(bn_df[bn_df.nam==bn_df.nam.min()].thang.min()):02d}"
                   f" → {int(bn_df.nam.max())}-T{int(bn_df[bn_df.nam==bn_df.nam.max()].thang.max()):02d}")
    st.divider()
    st.caption(f"Kho dữ liệu: {kho.ten}")
    if st.button("🔄 Tải lại dữ liệu", width="stretch"):
        st.cache_resource.clear()
        st.rerun()

(t1, t2, t3, t4, t5, t6, t7, t8) = st.tabs([
    "1️⃣ Nhập số liệu", "2️⃣ Nhập từ Excel", "3️⃣ Biến KT-XH",
    "4️⃣ HỒI QUY ĐA BIẾN", "5️⃣ Dự báo (4 phương pháp)",
    "6️⃣ Tổng hợp", "7️⃣ Danh mục trạm", "8️⃣ Xuất dữ liệu"])


def _thong_bao(ok, msg):
    (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)


# ══════════════════════════════════════════════════════ 1. NHẬP SỐ LIỆU
with t1:
    st.subheader("Nhập số liệu phụ tải theo tháng")
    if tram_df.empty:
        st.warning("Chưa có trạm. Vào tab 7️⃣ Danh mục trạm để thêm trước.")
    else:
        c = st.columns([2, 1, 1, 2])
        chon = c[0].selectbox("Trạm biến áp", (tram_df.ma_tram + " — " + tram_df.ten_tram).tolist(), key="n_tram")
        ma = chon.split(" — ")[0]
        nam = c[1].number_input("Năm", 2000, 2100, datetime.now().year, key="n_nam")
        thang = c[2].selectbox("Tháng", list(range(1, 13)), index=datetime.now().month - 1, key="n_thang")
        nhom = c[3].selectbox("Nhóm khách hàng (theo quy định EVNNPC)",
                              ["Nhóm 2 — < 1 triệu kWh/năm (hồi quy đa biến)",
                               "Nhóm 1 — ≥ 1 triệu kWh/năm (dự báo trực tiếp)"], key="n_nhom")

        with st.form("f_nhap"):
            a, b, cc = st.columns(3)
            kwh = a.number_input("Sản lượng (kWh)", min_value=0.0, value=0.0, step=1000.0, format="%.1f")
            pmax = b.number_input("Công suất cực đại (kW)", min_value=0.0, value=0.0, step=10.0, format="%.1f")
            gc = cc.text_input("Ghi chú")
            gui = st.form_submit_button("💾 LƯU SỐ LIỆU", type="primary", width="stretch")
        if gui:
            if kwh <= 0 and pmax <= 0:
                st.error("❌ Chưa nhập số liệu: cần ít nhất Sản lượng (kWh) hoặc Pmax (kW) > 0.")
            else:
                ok, msg, _ = kho.luu_so_lieu([{
                    "ma_tram": ma, "nam": nam, "thang": thang,
                    "san_luong_kwh": kwh or None, "p_max_kw": pmax or None,
                    "ghi_chu": gc, "nguoi_nhap": nguoi_nhap}])
                _thong_bao(ok, msg)

        st.divider()
        st.markdown("**Số liệu đã có của trạm này:**")
        d = sl_df[sl_df.ma_tram == ma] if not sl_df.empty else pd.DataFrame()
        if d.empty:
            st.info("Trạm này chưa có số liệu.")
        else:
            st.dataframe(d[["nam", "thang", "san_luong_kwh", "p_max_kw", "nguoi_nhap", "updated_at"]]
                         .sort_values(["nam", "thang"]), width="stretch", hide_index=True)
            st.caption(f"Tổng {len(d)} kỳ • trung bình {d.san_luong_kwh.mean():,.0f} kWh/tháng")

# ══════════════════════════════════════════════════════ 2. NHẬP EXCEL
with t2:
    st.subheader("Nhập nhiều dòng từ file Excel")
    st.markdown("Cột bắt buộc: `ma_tram`, `nam`, `thang`. Tùy chọn: `san_luong_kwh`, `p_max_kw`, `ghi_chu`.")
    mau = pd.DataFrame({"ma_tram": ["T01", "T01"], "nam": [2026, 2026], "thang": [1, 2],
                        "san_luong_kwh": [125000, 118000], "p_max_kw": [185, 178], "ghi_chu": ["", ""]})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        mau.to_excel(w, index=False, sheet_name="SoLieu")
    st.download_button("⬇️ Tải file Excel mẫu", buf.getvalue(), "mau_nhap_so_lieu.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    up = st.file_uploader("Chọn file Excel (.xlsx)", type=["xlsx", "xls"], key="up_xl")
    if up is not None:
        try:
            xl = pd.read_excel(up)
            xl.columns = [str(c2).strip().lower() for c2 in xl.columns]
            thieu = [c2 for c2 in ("ma_tram", "nam", "thang") if c2 not in xl.columns]
            if thieu:
                st.error("❌ File thiếu cột bắt buộc: " + ", ".join(thieu))
            else:
                st.markdown(f"**Xem trước {len(xl)} dòng:**")
                st.dataframe(xl.head(30), width="stretch", hide_index=True)
                if st.button("💾 LƯU TOÀN BỘ", type="primary"):
                    recs, loi = [], []
                    for i, r in xl.iterrows():
                        try:
                            recs.append({
                                "ma_tram": str(r["ma_tram"]).strip(), "nam": int(r["nam"]), "thang": int(r["thang"]),
                                "san_luong_kwh": float(r["san_luong_kwh"]) if "san_luong_kwh" in xl.columns and pd.notna(r["san_luong_kwh"]) else None,
                                "p_max_kw": float(r["p_max_kw"]) if "p_max_kw" in xl.columns and pd.notna(r["p_max_kw"]) else None,
                                "ghi_chu": str(r.get("ghi_chu", "") or ""), "nguoi_nhap": nguoi_nhap})
                        except Exception as e:
                            loi.append(f"dòng {i + 2}: {e}")
                    co = set(tram_df.ma_tram) if not tram_df.empty else set()
                    thieu_tram = sorted({r["ma_tram"] for r in recs} - co)
                    if thieu_tram:
                        st.error("❌ Mã trạm chưa có trong danh mục (vào tab 7 thêm trước): " + ", ".join(thieu_tram))
                    elif recs:
                        _thong_bao(*kho.luu_so_lieu(recs)[:2])
                        if loi:
                            st.warning("Dòng bị bỏ qua: " + "; ".join(loi[:5]))
        except Exception as e:
            st.error(f"❌ Không đọc được file: {e}")

# ══════════════════════════════════════════════════════ 3. BIẾN KT-XH
with t3:
    st.subheader("Biến kinh tế – xã hội theo tháng (dữ liệu đầu vào cho mô hình hồi quy)")
    st.info("Nhập các biến độc lập X theo tháng: **GDP/GRDP** (tỷ đồng), **tổng số khách hàng**, "
            "**nhiệt độ trung bình** (°C), **chỉ số làm mát CDD** (độ-ngày). "
            "Cần tối thiểu **20–24 kỳ** liên tục để mô hình đủ độ tin cậy thống kê.")
    with st.form("f_bn", clear_on_submit=False):
        c = st.columns(3)
        nam = c[0].number_input("Năm", 2000, 2100, datetime.now().year, key="bn_nam")
        thang = c[1].selectbox("Tháng", list(range(1, 13)), index=datetime.now().month - 1, key="bn_thang")
        c[2].markdown("&nbsp;")
        c2 = st.columns(4)
        gdp = c2[0].number_input("GDP/GRDP (tỷ đồng)", min_value=0.0, value=0.0, step=100.0, format="%.2f")
        so_kh = c2[1].number_input("Tổng số khách hàng", min_value=0.0, value=0.0, step=100.0, format="%.0f")
        nhiet = c2[2].number_input("Nhiệt độ TB (°C)", min_value=-10.0, value=0.0, step=0.1, format="%.1f")
        cdd = c2[3].number_input("CDD (độ-ngày)", min_value=0.0, value=0.0, step=1.0, format="%.1f")
        gc = st.text_input("Ghi chú")
        gui = st.form_submit_button("💾 LƯU BIẾN KT-XH", type="primary", width="stretch")
    if gui:
        if gdp <= 0 and so_kh <= 0 and nhiet == 0 and cdd <= 0:
            st.error("❌ Chưa nhập giá trị nào — cần ít nhất 1 biến.")
        else:
            _thong_bao(*kho.luu_bien_ngoai([{
                "nam": nam, "thang": thang, "gdp": gdp or None, "so_kh": so_kh or None,
                "nhiet_do": nhiet or None, "cdd": cdd or None,
                "ghi_chu": gc, "nguoi_nhap": nguoi_nhap}])[:2])

    st.divider()
    if bn_df.empty:
        st.warning("Chưa có dữ liệu biến KT-XH. Mô hình hồi quy ở tab 4️⃣ cần dữ liệu này.")
    else:
        st.markdown(f"**Đã có {len(bn_df)} kỳ biến KT-XH:**")
        st.dataframe(bn_df.sort_values(["nam", "thang"]), width="stretch", hide_index=True)
        cx = st.columns([2, 1, 1])
        xn = cx[0].selectbox("Xóa kỳ", [f"{int(r.nam)}-T{int(r.thang):02d}" for r in bn_df.itertuples()], key="bn_x")
        if cx[1].button("🗑️ XÓA KỲ NÀY"):
            yy, tt = xn.split("-T")
            _thong_bao(*kho.xoa_bien_ngoai(int(yy), int(tt)))
            st.cache_resource.clear(); st.rerun()

# ══════════════════════════════════════════════════════ 4. HỒI QUY ĐA BIẾN
with t4:
    st.subheader("MÔ HÌNH HỒI QUY ĐA BIẾN (theo Hướng dẫn nghiệp vụ EVNNPC)")
    st.caption("Yi = β0 + β1·X1i + … + βk·Xki + Ui   •   Áp dụng cho nhóm khách hàng < 1 triệu kWh/năm")

    if sl_df.empty or bn_df.empty:
        st.warning("Cần có **cả** số liệu phụ tải (tab 1️⃣/2️⃣) **và** biến KT-XH (tab 3️⃣) mới chạy được mô hình.")
    else:
        c = st.columns([2, 2, 2, 1])
        pham_vi = c[0].radio("Biến phụ thuộc Y", ["Tổng toàn đơn vị", "Một trạm"], horizontal=True)
        ma_chon = None
        if pham_vi == "Một trạm":
            ma_chon = c[1].selectbox("Chọn trạm", sorted(sl_df.ma_tram.unique()), key="rq_tram")
        else:
            c[1].markdown("&nbsp;")
        ct_y = c[2].selectbox("Chỉ tiêu Y", ["san_luong_kwh", "p_max_kw"], key="rq_y",
                              format_func=lambda x: "Sản lượng (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        alpha_pc = c[3].selectbox("Độ tin cậy", [95, 99, 90], index=0, key="rq_alpha")

        # dựng chuỗi Y theo tháng
        d = sl_df if ma_chon is None else sl_df[sl_df.ma_tram == ma_chon]
        y_thang = (d.dropna(subset=[ct_y]).groupby(["nam", "thang"], as_index=False)[ct_y]
                   .sum().rename(columns={ct_y: "Y"}))
        hop = y_thang.merge(bn_df[["nam", "thang", "gdp", "so_kh", "nhiet_do", "cdd"]],
                            on=["nam", "thang"], how="inner").sort_values(["nam", "thang"])
        hop["t"] = range(1, len(hop) + 1)

        COT_X = {"gdp": "GDP/GRDP", "so_kh": "Số khách hàng",
                 "nhiet_do": "Nhiệt độ TB", "cdd": "CDD", "t": "Thời gian (t)"}
        mac_dinh = [k for k in ("gdp", "so_kh") if k in hop.columns and hop[k].notna().any()]
        bien_chon = st.multiselect("Chọn các biến độc lập X", list(COT_X.keys()), default=mac_dinh,
                                   format_func=lambda k: COT_X[k], key="rq_x")

        n = hop["Y"].notna().sum()
        k = len(bien_chon)
        m1, m2, m3 = st.columns(3)
        m1.metric("Số kỳ quan sát (n)", n)
        m2.metric("Số biến độc lập (k)", k)
        m3.metric("Trạng thái", "Đủ điều kiện" if n >= 20 and n > k + 1 else "Chưa đủ")
        if n < 20:
            st.warning(f"⚠️ Quy định EVNNPC yêu cầu tối thiểu **20–24 kỳ quan sát**, hiện có **{n}**. "
                       "Kết quả chỉ mang tính tham khảo.")
        if k == 0:
            st.info("Hãy chọn ít nhất 1 biến độc lập X.")
        elif n <= k + 1:
            st.error("Số kỳ quan sát phải lớn hơn số biến + 1.")

        if k >= 1 and n > k + 1 and st.button("▶️ CHẠY MÔ HÌNH HỒI QUY", type="primary"):
            st.session_state["kq_hq"] = None
            h = hop.dropna(subset=["Y"] + bien_chon)
            try:
                m = R.hoi_quy_da_bien(h[bien_chon].values, h["Y"].values,
                                      [COT_X[b] for b in bien_chon], alpha=1 - alpha_pc / 100)
                st.session_state["kq_hq"] = {"m": m, "bien": bien_chon, "hop": h}
            except Exception as e:
                st.error(f"❌ Không chạy được mô hình: {e}")

        if st.session_state.get("kq_hq"):
            kq = st.session_state["kq_hq"]; m = kq["m"]
            st.success(f"✅ Mô hình chạy thành công trên **{m['n']} kỳ quan sát** với **{m['k']} biến độc lập**.")

            # ---------- Regression Statistics
            st.markdown("### 📊 Bảng 1. Regression Statistics (chỉ số hồi quy)")
            rs = m["regression_statistics"]
            st.dataframe(pd.DataFrame([
                ["Multiple R (hệ số tương quan bội)", f"{rs['Multiple R']:.5f}",
                 "Càng gần 1 → tương quan càng mạnh"],
                ["R Square (R² — hệ số xác định)", f"{rs['R Square']:.5f}",
                 f"{rs['R Square']*100:.2f}% biến thiên của Y được giải thích bởi các biến X"],
                ["Adjusted R Square (R² hiệu chỉnh)", f"{rs['Adjusted R Square']:.5f}",
                 "Mức độ phù hợp thực chất (đã loại trừ tăng ảo khi thêm biến)"],
                ["Standard Error (sai số chuẩn)", f"{rs['Standard Error']:,.2f}",
                 "Độ phân tán của điểm quan sát quanh đường hồi quy — càng nhỏ càng tốt"],
                ["Observations (số kỳ quan sát)", f"{rs['Observations']}",
                 "Quy định EVNNPC: tối thiểu 20–24 kỳ"],
            ], columns=["Chỉ số thống kê", "Giá trị", "Ý nghĩa"]), width="stretch", hide_index=True)

            # ---------- ANOVA
            st.markdown("### 📊 Bảng 2. ANOVA (kiểm định F)")
            an = m["anova"]
            st.dataframe(pd.DataFrame([
                ["Hồi quy (Regression)", an["df"][0], f"{an['SS'][0]:,.2f}", f"{an['MS'][0]:,.2f}", f"{an['F']:,.4f}", f"{an['Significance F']:.4e}"],
                ["Phần dư (Residual)", an["df"][1], f"{an['SS'][1]:,.2f}", f"{an['MS'][1]:,.2f}", "", ""],
                ["Tổng (Total)", an["df"][2], f"{an['SS'][2]:,.2f}", "", "", ""],
            ], columns=["Nguồn biến thiên", "df", "SS", "MS", "F", "Significance F"]),
                width="stretch", hide_index=True)
            if an["Significance F"] < 0.05:
                st.success(f"✔ Bác bỏ H₀ (β₁ = … = βₖ = 0). Mô hình **có ý nghĩa thống kê** "
                           f"ở mức ý nghĩa 5% (Sig. F = {an['Significance F']:.4e} < 0,05).")
            else:
                st.error(f"✘ Chưa bác bỏ được H₀ (Sig. F = {an['Significance F']:.4f} ≥ 0,05). "
                         "Mô hình **chưa có ý nghĩa thống kê** — cần xem lại biến hoặc thêm số liệu.")

            # ---------- Coefficients
            st.markdown("### 📊 Bảng 3. Coefficients (hệ số hồi quy)")
            # LƯU Ý: KHÔNG đổi tên "Coefficient" -> "Hệ số" vì sẽ TRÙNG với cột "Hệ số"
            # (tên biến) đã có sẵn => pyarrow không chuyển được DataFrame.
            cd = m["coeff_df"].copy()
            cd["P-value"] = cd["P-value"].apply(
                lambda v: ("—" if v != v else f"{v:.4e}"))
            cd = cd.rename(columns={"Hệ số": "Hệ số (biến)", "Std Error": "Sai số chuẩn"})
            hien_cot = ["Hệ số (biến)", "Coefficient", "Sai số chuẩn", "t Stat", "P-value",
                        "Cận dưới 95%", "Cận trên 95%", "Ý nghĩa"]
            hien_cot = [c2 for c2 in hien_cot if c2 in cd.columns]
            st.dataframe(cd[hien_cot], width="stretch", hide_index=True)
            for _, r in cd.iterrows():
                if "Intercept" not in str(r["Hệ số (biến)"]):
                    if r["P-value"] != "nan" and float(r["P-value"]) < 0.05:
                        st.caption(f"✔ Biến **{r['Hệ số (biến)']}** có ý nghĩa thống kê (P < 0,05).")
                    else:
                        st.caption(f"⚠️ Biến **{r['Hệ số (biến)']}** KHÔNG có ý nghĩa thống kê (P ≥ 0,05) — "
                                   "nên cân nhắc loại bỏ.")

            # ---------- Phương trình
            st.markdown("### 🧮 Phương trình dự báo")
            st.code(R.phuong_trinh(m), language="text")

            # ---------- Dự báo kỳ tới
            st.markdown(f"### 🔮 Dự báo kỳ tới (tháng {int(kq['hop'].thang.iloc[-1])}/{int(kq['hop'].nam.iloc[-1])} + 1)")
            st.caption("Nhập giá trị ước tính các biến X của kỳ tới (GDP, số KH… theo kế hoạch/kế hoạch phát triển KH).")
            cu = kq["hop"].iloc[-1]
            xs = []
            cols = st.columns(len(kq["bien"]))
            for i, b in enumerate(kq["bien"]):
                goi_y = float(cu[b]) if pd.notna(cu[b]) else 0.0
                xs.append(cols[i].number_input(f"{COT_X[b]} (kỳ tới)", value=goi_y, key=f"xt_{b}"))
            if st.button("🔮 TÍNH DỰ BÁO", type="primary"):
                kqdb = R.du_bao_kem_khoang_tin_cay(m, xs)
                st.session_state["kq_db"] = kqdb
            if st.session_state.get("kq_db"):
                kqdb = st.session_state["kq_db"]
                a, b2, c3 = st.columns(3)
                a.metric("Y dự báo", f"{kqdb['Y_du_bao']:,.1f}")
                b2.metric("Sai số chuẩn dự báo", f"{kqdb['sai_so_chuan_du_bao']:,.1f}")
                c3.metric(f"Khoảng tin cậy {int(kqdb['do_tin_cay']*100)}%",
                          f"{kqdb['can_duoi']:,.0f} → {kqdb['can_tren']:,.0f}")
                st.info(f"Kết quả dự báo: **{kqdb['Y_du_bao']:,.1f}** "
                        f"(dao động trong khoảng {kqdb['can_duoi']:,.0f} – {kqdb['can_tren']:,.0f} "
                        f"với độ tin cậy {int(kqdb['do_tin_cay']*100)}%)")

            # ---------- Kiểm soát sai số
            st.divider()
            st.markdown("### 🎯 Kiểm soát sai số theo quy định EVNNPC (dải cho phép ± 1,5%)")
            st.caption("Đối chiếu kết quả dự báo của mô hình với số liệu thực tế theo từng kỳ.")
            with st.expander("Xem kiểm soát sai số trên chuỗi dữ liệu lịch sử", expanded=True):
                mm = R.mape(m)
                st.metric("MAPE mô hình trên chuỗi lịch sử", f"{mm:.2f}%")
                if mm <= 1.5:
                    st.success(f"✅ ĐẠT: sai số bình quân {mm:.2f}% nằm trong dải ±1,5% theo quy định.")
                elif mm <= 3:
                    st.warning(f"⚠️ Gần ngưỡng: {mm:.2f}% (quy định ±1,5%) — cần rà soát thêm số liệu.")
                else:
                    st.error(f"❌ VƯỢT ngưỡng: {mm:.2f}% (> ±1,5%) — phải xem lại biến/chuỗi số liệu "
                             "và giải trình nguyên nhân theo Phụ lục II.")
                kt2 = kq["hop"][["nam", "thang", "Y"]].copy()
                kt2["Y dự báo"] = m["y_hat"]
                kt2["Sai số %"] = np.abs((kt2["Y dự báo"] - kt2["Y"]) / kt2["Y"].replace(0, np.nan) * 100)
                kt2["Đạt ±1,5%"] = np.where(kt2["Sai số %"] <= 1.5, "✅", "❌")
                st.dataframe(kt2.round(2).rename(columns={"nam": "Năm", "thang": "Tháng", "Y": "Thực tế"}),
                             width="stretch", hide_index=True)

            # ---------- Xuất
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as w:
                pd.DataFrame([m["regression_statistics"]]).to_excel(w, index=False, sheet_name="RegressionStatistics")
                pd.DataFrame([{"Nguồn": "Hồi quy", "df": an["df"][0], "SS": an["SS"][0], "MS": an["MS"][0], "F": an["F"], "SignificanceF": an["Significance F"]},
                              {"Nguồn": "Phần dư", "df": an["df"][1], "SS": an["SS"][1], "MS": an["MS"][1], "F": None, "SignificanceF": None},
                              {"Nguồn": "Tổng", "df": an["df"][2], "SS": an["SS"][2], "MS": None, "F": None, "SignificanceF": None}
                              ]).to_excel(w, index=False, sheet_name="ANOVA")
                m["coeff_df"].to_excel(w, index=False, sheet_name="Coefficients")
                kq["hop"].to_excel(w, index=False, sheet_name="DuLieuMoHinh")
            st.download_button("⬇️ Tải toàn bộ kết quả hồi quy (Excel)", buf.getvalue(),
                               f"hoiquy_{'toan_don_vi' if ma_chon is None else ma_chon}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

            with st.expander("📌 Giải thích chỉ tiêu & lưu ý nghiệp vụ"):
                st.markdown("""
- **Multiple R** — hệ số tương quan bội, càng gần 1 thì quan hệ tuyến tính càng mạnh.
- **R²** — % biến thiên của Y được các biến X giải thích. **Adjusted R²** — hiệu chỉnh theo số biến, dùng để so sánh các mô hình.
- **Standard Error** — sai số chuẩn của mô hình, dùng để ước lượng dải dao động dự báo.
- **F & Significance F** — kiểm định H₀: mọi β = 0. Nếu Sig. F < 0,05 thì mô hình có ý nghĩa (độ tin cậy > 95%).
- **Coefficient** — lượng Y thay đổi khi biến X tương ứng tăng 1 đơn vị (các biến khác giữ nguyên).
- **t Stat & P-value** — kiểm định ý nghĩa của từng biến. P < 0,05 → biến có ý nghĩa.
- **Cận dưới / Cận trên** — khoảng tin cậy của hệ số.
- **Quy định:** kết quả phải cập nhật lên phần mềm **trước ngày 25 hằng tháng**; sai số bắt buộc trong dải **±1,5%**.
                """)

# ══════════════════════════════════════════════════════ 5. DỰ BÁO 4 PP
with t5:
    st.subheader("Dự báo bằng các phương pháp thống kê khác (đối chứng)")
    st.caption("Theo mục 5 tài liệu hướng dẫn: ngoại suy, tăng trưởng, mùa vụ — dùng để **đối chứng** "
               "với kết quả hồi quy đa biến ở tab 4️⃣.")
    if sl_df.empty:
        st.warning("Chưa có số liệu.")
    else:
        c = st.columns([2, 2, 2, 1, 1])
        ma = c[0].selectbox("Trạm", sorted(sl_df.ma_tram.unique()), key="d_tram")
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="d_ct",
                            format_func=lambda x: "Sản lượng (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="d_pp", format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 24, 3, key="d_sok")
        stw = c[4].number_input("Cửa sổ TB", 2, 12, 3, key="d_st")
        d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
        if len(d) < 3:
            st.info("Chưa đủ số liệu (cần ≥ 3 kỳ).")
        else:
            mape_v = C.danh_gia(C._chuan_hoa(d, ct), ct, pp, int(stw))
            kq = C.du_bao_tram(d, ct, pp, int(sok), int(stw))
            k = st.columns(3)
            k[0].metric("Số kỳ lịch sử", len(d))
            k[1].metric("MAPE", "—" if pd.isna(mape_v) else f"{mape_v:.2f}%")
            k[2].metric("Phương pháp", C.PHUONG_PHAP[pp])
            kq2 = kq.copy(); kq2["Kỳ"] = kq2.nam.astype(str) + "-T" + kq2.thang.astype(str).str.zfill(2)
            st.dataframe(kq2[["Kỳ", "gia_tri_du_bao"]].rename(columns={"gia_tri_du_bao": "Giá trị dự báo"}),
                         width="stretch", hide_index=True)
            st.markdown("**Ngoại suy hàm mũ (tham khảo):**")
            st.write(", ".join(f"{v:,.1f}" for v in R.ngoai_suy_ham_mu(d[ct].values, int(sok))))
            st.markdown("**Diễn biến lịch sử:**")
            st.line_chart(d.set_index(d.nam.astype(str) + "-T" + d.thang.astype(str).str.zfill(2))[ct])
            cache = st.columns(2)
            if len(d) >= 3:
                hsdh = R.he_so_dan_hoi(d[ct].values, np.arange(len(d)))
                cache[0].metric("Hệ số đàn hồi theo xu thế", f"{hsdh['E_trung_binh']:.4f}"
                                if np.isfinite(hsdh['E_trung_binh']) else "—")

# ══════════════════════════════════════════════════════ 6. TỔNG HỢP
with t6:
    st.subheader("Dự báo tổng hợp nhiều trạm")
    if sl_df.empty:
        st.warning("Chưa có số liệu.")
    else:
        c = st.columns([3, 2, 2, 1])
        ds_chon = c[0].multiselect("Chọn các trạm", sorted(sl_df.ma_tram.unique()),
                                   default=sorted(sl_df.ma_tram.unique())[:5])
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="th_ct",
                            format_func=lambda x: "Sản lượng (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="th_pp", format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 12, 3, key="th_sok")
        if not ds_chon:
            st.info("Chọn ít nhất 1 trạm.")
        else:
            rows, tong = [], {}
            for ma in ds_chon:
                d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
                if len(d) < 3:
                    rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None, "MAPE (%)": None, "Ghi chú": "chưa đủ số liệu"})
                    continue
                try:
                    f = C.du_bao_tram(d, ct, pp, int(sok), 3)
                    mm = C.danh_gia(C._chuan_hoa(d, ct), ct, pp)
                    rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": round(f.gia_tri_du_bao.iloc[0], 1),
                                 "MAPE (%)": None if pd.isna(mm) else round(mm, 2), "Ghi chú": C.PHUONG_PHAP[pp]})
                    for r in f.itertuples():
                        tong[(r.nam, r.thang)] = tong.get((r.nam, r.thang), 0) + r.gia_tri_du_bao
                except Exception as e:
                    rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None, "MAPE (%)": None, "Ghi chú": f"lỗi: {e}"})
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if tong:
                st.markdown("**Tổng dự báo toàn bộ trạm đã chọn:**")
                tf = pd.DataFrame([{"Kỳ": f"{n}-T{th:02d}", "Tổng dự báo": round(v, 1)} for (n, th), v in sorted(tong.items())])
                st.dataframe(tf, width="stretch", hide_index=True)
                buf = io.BytesIO()
                with pd.ExcelWriter(buf, engine="openpyxl") as w:
                    pd.DataFrame(rows).to_excel(w, index=False, sheet_name="TheoTram")
                    tf.to_excel(w, index=False, sheet_name="TongHop")
                st.download_button("⬇️ Tải báo cáo tổng hợp", buf.getvalue(), "dubao_tonghop.xlsx",
                                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ══════════════════════════════════════════════════════ 7. DANH MỤC TRẠM
with t7:
    st.subheader("Danh mục trạm biến áp")
    with st.form("f_tram", clear_on_submit=True):
        c = st.columns([1, 2, 2, 2])
        ma = c[0].text_input("Mã trạm *", placeholder="T01")
        ten = c[1].text_input("Tên trạm *", placeholder="TBA Thị trấn 1")
        db = c[2].text_input("Địa bàn (xã/thị trấn)")
        loai = c[3].text_input("Loại phụ tải")
        gc = st.text_input("Ghi chú")
        gui = st.form_submit_button("💾 LƯU TRẠM", type="primary")
    if gui:
        ok, msg = kho.them_tram(ma, ten, db, loai, gc)
        _thong_bao(ok, msg)
        if ok:
            st.cache_resource.clear()
    if not tram_df.empty:
        st.dataframe(tram_df, width="stretch", hide_index=True)
        st.divider()
        chon_xoa = st.selectbox("Chọn trạm cần xóa", tram_df.ma_tram, key="x_tram")
        st.caption("⚠️ Xóa trạm sẽ xóa toàn bộ số liệu của trạm đó.")
        if st.button("🗑️ XÓA TRẠM"):
            _thong_bao(*kho.xoa_tram(chon_xoa))
            st.cache_resource.clear(); st.rerun()

# ══════════════════════════════════════════════════════ 8. XUẤT DỮ LIỆU
with t8:
    st.subheader("Xuất toàn bộ dữ liệu")
    if sl_df.empty and bn_df.empty:
        st.info("Chưa có dữ liệu.")
    else:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            if not sl_df.empty:
                sl_df.to_excel(w, index=False, sheet_name="SoLieuPhuTai")
            if not tram_df.empty:
                tram_df.to_excel(w, index=False, sheet_name="DanhMucTram")
            if not bn_df.empty:
                bn_df.to_excel(w, index=False, sheet_name="BienKTXH")
        st.download_button("⬇️ Tải toàn bộ dữ liệu (Excel)", buf.getvalue(),
                           f"du_lieu_phu_tai_{datetime.now():%Y%m%d}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if not sl_df.empty:
            st.dataframe(sl_df, width="stretch", hide_index=True)
        if ONLINE:
            st.info("Dữ liệu lưu trên Supabase nên đã được sao lưu tự động trên đám mây.")
        else:
            st.warning("Đang chạy cục bộ. Khai báo Supabase trong Secrets để dùng chung online.")
