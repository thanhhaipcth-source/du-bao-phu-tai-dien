"""
HỆ THỐNG DỰ BÁO PHỤ TẢI ĐIỆN NĂNG — BẢN EVNNPC + THỜI TIẾT + MÁY TỰ HỌC
=========================================================================
Chạy máy :  streamlit run du_bao_phu_tai.py
Triển khai: GitHub -> Streamlit Community Cloud

Đặc điểm theo yêu cầu nghiệp vụ Điện lực Thường Xuân:
  • Chạy TRƯỚC NGÀY 10 tháng N để dự báo cho tháng N+1.
  • KHÔNG tách nhóm >1 triệu / <1 triệu kWh — mô hình thống nhất cho mọi trạm.
  • Tự lấy DỰ BÁO THỜI TIẾT tháng N+1 (nhiệt độ max/min/TB, giờ nắng, lượng mưa, giờ mưa)
    từ Open-Meteo (miễn phí, không cần API key) và lưu lại.
  • Sau khi tháng kết thúc: lấy thời tiết THỰC TẾ + thương phẩm thực tế -> MÁY TỰ HỌC
    điều chỉnh hệ số phụ thuộc thời tiết, sai số giảm dần.
  • Không dùng GDP/GRDP (địa phương nhỏ không có số liệu thực tế).
  • Danh mục trạm nhập từ Excel; loại phụ tải MỞ RỘNG ĐƯỢC (có hệ số ảnh hưởng nhiệt độ/mưa).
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
import hoc_may as H
import regression as R
import weather as W

st.set_page_config(page_title="Dự báo Phụ tải Điện năng", page_icon="⚡", layout="wide")


def _phien_ban() -> str:
    try:
        return hashlib.md5((inspect.getsource(DL) + inspect.getsource(H)).encode()).hexdigest()[:10]
    except Exception:
        return "v1"


@st.cache_resource(show_spinner="Đang kết nối kho dữ liệu...")
def _kho(phien_ban: str):
    try:
        secrets = st.secrets
    except Exception:
        secrets = None
    return DL.lay_backend(secrets)


kho, che_do = _kho(_phien_ban())
ONLINE = isinstance(kho, DL.SupabaseBackend)

st.title("⚡ DỰ BÁO PHỤ TẢI ĐIỆN NĂNG")
st.caption("Thời tiết tự động (Open-Meteo) • Máy tự học • Kiểm soát sai số ±1,5% • Chạy trước ngày 10")

with st.sidebar:
    (st.success if ONLINE else st.warning)(("🌐 ĐANG CHẠY ONLINE" if ONLINE else "💾 ĐANG CHẠY OFFLINE")
                                           + "\n\n" + che_do)
    nguoi_nhap = st.text_input("👤 Người nhập", placeholder="Họ và tên của bạn")
    st.divider()
    tram_df = kho.doc_tram()
    sl_df = kho.doc_so_lieu()
    tt_df = kho.doc_thoi_tiet()
    loai_df = kho.doc_loai_pt()
    ms_df = kho.doc_muc_song()
    st.metric("Số trạm", len(tram_df))
    st.metric("Số dòng số liệu", len(sl_df))
    st.metric("Số kỳ thời tiết", len(tt_df))
    # đếm ngược hạn chót ngày 10
    hn = datetime.now()
    if hn.day <= 10:
        st.info(f"⏰ Còn **{10 - hn.day}** ngày tới hạn báo cáo ngày 10/{hn.month}/{hn.year}")
    else:
        st.warning(f"⚠️ Đã QUÁ hạn ngày 10/{hn.month}. Cần hoàn thành dự báo tháng {hn.month + 1 if hn.month < 12 else 1}.")
    if st.button("🔄 Tải lại dữ liệu", width="stretch"):
        st.cache_resource.clear(); st.rerun()

(t1, t2, t3, t4, t5, t6, t7, t8) = st.tabs([
    "1️⃣ Nhập số liệu", "2️⃣ Nhập từ Excel", "3️⃣ 🌦️ Thời tiết",
    "4️⃣ 🧠 TỰ HỌC & DỰ BÁO N+1", "5️⃣ Dự báo đối chứng",
    "6️⃣ Tổng hợp", "7️⃣ Danh mục trạm", "8️⃣ Xuất dữ liệu"])


def tb(ok, msg):
    (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)


# ══════════════════════════════════════════════════ 1
with t1:
    st.subheader("Nhập điện thương phẩm theo tháng")
    if tram_df.empty:
        st.warning("Chưa có trạm. Vào tab 7️⃣ để thêm (hoặc nhập từ Excel).")
    else:
        c = st.columns([3, 1, 1])
        chon = c[0].selectbox("Trạm biến áp", (tram_df.ma_tram + " — " + tram_df.ten_tram).tolist(), key="n_tram")
        ma = chon.split(" — ")[0]
        nam = c[1].number_input("Năm", 2000, 2100, datetime.now().year, key="n_nam")
        thang = c[2].selectbox("Tháng", list(range(1, 13)), index=datetime.now().month - 1, key="n_thang")
        with st.form("f_nhap"):
            a, b, cc = st.columns(3)
            kwh = a.number_input("Điện thương phẩm (kWh)", min_value=0.0, value=0.0, step=1000.0, format="%.1f")
            pmax = b.number_input("Công suất cực đại (kW)", min_value=0.0, value=0.0, step=10.0, format="%.1f")
            gc = cc.text_input("Ghi chú")
            gui = st.form_submit_button("💾 LƯU SỐ LIỆU", type="primary", width="stretch")
        if gui:
            if kwh <= 0 and pmax <= 0:
                st.error("❌ Cần nhập ít nhất Điện thương phẩm hoặc Pmax > 0.")
            else:
                tb(*kho.luu_so_lieu([{"ma_tram": ma, "nam": nam, "thang": thang,
                                      "san_luong_kwh": kwh or None, "p_max_kw": pmax or None,
                                      "ghi_chu": gc, "nguoi_nhap": nguoi_nhap}])[:2])
        d = sl_df[sl_df.ma_tram == ma] if not sl_df.empty else pd.DataFrame()
        if not d.empty:
            st.markdown("**Đã có:**")
            st.dataframe(d[["nam", "thang", "san_luong_kwh", "p_max_kw", "nguoi_nhap", "updated_at"]]
                         .sort_values(["nam", "thang"]), width="stretch", hide_index=True)

# ══════════════════════════════════════════════════ 2
with t2:
    st.subheader("Nhập số liệu từ file Excel")
    st.markdown("Cột bắt buộc: `ma_tram`, `nam`, `thang`. Tùy chọn: `san_luong_kwh`, `p_max_kw`, `ghi_chu`.")
    mau = pd.DataFrame({"ma_tram": ["T01", "T01"], "nam": [2026, 2026], "thang": [1, 2],
                        "san_luong_kwh": [125000, 118000], "p_max_kw": [185, 178], "ghi_chu": ["", ""]})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        mau.to_excel(w, index=False, sheet_name="SoLieu")
    st.download_button("⬇️ File mẫu", buf.getvalue(), "mau_nhap_so_lieu.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    up = st.file_uploader("Chọn file .xlsx", type=["xlsx", "xls"], key="up_sl")
    if up is not None:
        try:
            xl = pd.read_excel(up); xl.columns = [str(c).strip().lower() for c in xl.columns]
            thieu = [c for c in ("ma_tram", "nam", "thang") if c not in xl.columns]
            if thieu:
                st.error("❌ Thiếu cột: " + ", ".join(thieu))
            else:
                st.dataframe(xl.head(30), width="stretch", hide_index=True)
                if st.button("💾 LƯU TOÀN BỘ", type="primary"):
                    recs, loi = [], []
                    for i, r in xl.iterrows():
                        try:
                            recs.append({"ma_tram": str(r["ma_tram"]).strip(), "nam": int(r["nam"]),
                                         "thang": int(r["thang"]),
                                         "san_luong_kwh": float(r["san_luong_kwh"]) if pd.notna(r.get("san_luong_kwh")) else None,
                                         "p_max_kw": float(r["p_max_kw"]) if pd.notna(r.get("p_max_kw")) else None,
                                         "ghi_chu": str(r.get("ghi_chu", "") or ""), "nguoi_nhap": nguoi_nhap})
                        except Exception as e:
                            loi.append(f"dòng {i+2}: {e}")
                    thieu_tram = sorted({r["ma_tram"] for r in recs} - set(tram_df.ma_tram))
                    if thieu_tram:
                        st.error("❌ Mã trạm chưa có (vào tab 7 thêm trước): " + ", ".join(thieu_tram))
                    elif recs:
                        tb(*kho.luu_so_lieu(recs)[:2])
        except Exception as e:
            st.error(f"❌ Không đọc được file: {e}")

# ══════════════════════════════════════════════════ 3 — THỜI TIẾT
with t3:
    st.subheader("🌦️ Số liệu thời tiết theo tháng")
    st.info("Nguồn: **Open-Meteo** (miễn phí, không cần API key). "
            "Dữ liệu lịch sử lấy tự động; tháng chưa xảy ra sẽ ghép **dự báo 16 ngày** "
            "với **khí hậu trung bình nhiều năm** cùng tháng.")
    c = st.columns([2, 2, 1, 1])
    toa_do = c[0].text_input("Địa bàn (tìm toạ độ tự động)", value="Thường Xuân")
    lat = c[1].number_input("Vĩ độ", value=W.TOA_DO_MAC_DINH["lat"], format="%.5f")
    lon = c[2].number_input("Kinh độ", value=W.TOA_DO_MAC_DINH["lon"], format="%.5f")
    c[3].markdown("&nbsp;")

    cc = st.columns(4)
    nam_tu = cc[0].number_input("Từ năm", 1990, 2100, max(1990, datetime.now().year - 5), key="tt_tu")
    nam_den = cc[1].number_input("Đến năm", 1990, 2100, datetime.now().year, key="tt_den")
    st.divider()
    b1, b2, b3 = st.columns(3)
    if b1.button("🔎 Tìm toạ độ theo tên", width="stretch"):
        td = W.tim_toa_do(toa_do)
        st.success(f"Toạ độ: **{td['lat']:.5f}, {td['lon']:.5f}** — {td['ten']} (anh nhập lại 2 ô trên)") if td \
            else st.error("Không tìm thấy địa bàn.")
    if b2.button("📥 LẤY THỜI TIẾT THỰC TẾ (lịch sử)", type="primary", width="stretch"):
        try:
            with st.spinner("Đang tải từ Open-Meteo..."):
                g = W.lich_su(int(nam_tu), int(nam_den), lat, lon)
            if g.empty:
                st.error("Không lấy được dữ liệu.")
            else:
                recs = [{"nam": int(r.nam), "thang": int(r.thang),
                         "tt_t_max": r.t_max, "tt_t_min": r.t_min, "tt_t_tb": r.t_tb,
                         "tt_gio_nang": r.gio_nang, "tt_luong_mua": r.luong_mua, "tt_gio_mua": r.gio_mua,
                         "nguon": "Open-Meteo (thực tế)", "nguoi_nhap": nguoi_nhap} for r in g.itertuples()]
                tb(*kho.luu_thoi_tiet(recs)[:2])
                st.cache_resource.clear()
                st.rerun()
        except Exception as e:
            st.error(f"❌ Lỗi lấy dữ liệu: {e}")
    if b3.button("🔮 LẤY DỰ BÁO THÁNG N+1", width="stretch"):
        try:
            with st.spinner("Đang lấy dự báo thời tiết..."):
                nm, th = W.thang_tiep_theo(datetime.now().year, datetime.now().month)
                kq = W.uoc_luong_thang(nm, th, lat, lon)
            if not kq:
                st.error("Không lấy được dự báo.")
            else:
                tb(*kho.luu_thoi_tiet([{"nam": nm, "thang": th, "db_t_max": kq.get("t_max"),
                                        "db_t_min": kq.get("t_min"), "db_t_tb": kq.get("t_tb"),
                                        "db_gio_nang": kq.get("gio_nang"), "db_luong_mua": kq.get("luong_mua"),
                                        "db_gio_mua": kq.get("gio_mua"), "nguon": kq.get("nguon"),
                                        "nguoi_nhap": nguoi_nhap}])[:2])
                st.info(f"Tháng **{th}/{nm}**: Ttb {kq.get('t_tb')}°C · nắng {kq.get('gio_nang')}h · "
                        f"mưa {kq.get('luong_mua')}mm · giờ mưa {kq.get('gio_mua')}h — {kq.get('nguon')}")
                st.cache_resource.clear()
        except Exception as e:
            st.error(f"❌ Lỗi: {e}")

    st.divider()
    if tt_df.empty:
        st.warning("Chưa có dữ liệu thời tiết. Bấm nút 📥 ở trên.")
    else:
        st.markdown(f"**Đã có {len(tt_df)} kỳ thời tiết** (tt_ = thực tế, db_ = dự báo):")
        cot = [c for c in ["nam", "thang", "tt_t_max", "tt_t_min", "tt_t_tb", "tt_gio_nang",
                           "tt_luong_mua", "tt_gio_mua", "db_t_tb", "db_gio_nang",
                           "db_luong_mua", "db_gio_mua", "nguon"] if c in tt_df.columns]
        st.dataframe(tt_df[cot].sort_values(["nam", "thang"], ascending=False),
                     width="stretch", hide_index=True)

# ══════════════════════════════════════════════════ 4 — TỰ HỌC & DỰ BÁO
with t4:
    st.subheader("🧠 MÁY TỰ HỌC & DỰ BÁO THÁNG N+1")
    st.caption("Hệ thống lấy thời tiết thực tế + điện thương phẩm thực tế để TỰ HỌC, "
               "rồi dùng thời tiết dự báo của tháng N+1 để tính kết quả.")

    if sl_df.empty or tt_df.empty:
        st.warning("Cần có **số liệu điện thương phẩm** (tab 1/2) **và** **dữ liệu thời tiết** (tab 3).")
    else:
        c = st.columns([2, 3, 1])
        pham_vi = c[0].selectbox("Huấn luyện cho", ["Tổng toàn đơn vị", "Từng loại phụ tải", "Một trạm"], key="ml_pv")
        loc = None
        if pham_vi == "Từng loại phụ tải":
            loc = c[1].multiselect("Chọn loại phụ tải", loai_df.ten_loai.tolist(),
                                   default=loai_df.ten_loai.tolist()[:1], key="ml_loai")
        elif pham_vi == "Một trạm":
            loc = c[1].selectbox("Chọn trạm", sorted(sl_df.ma_tram.unique()), key="ml_tram")
        bien = c[1].multiselect("Biến thời tiết đưa vào mô hình", list(H.BIEN_THOI_TIET.keys()),
                                default=H.BIEN_MAC_DINH, format_func=lambda k: H.BIEN_THOI_TIET[k], key="ml_bien")

        # ---- MỨC SỐNG: điều chỉnh độ nhạy nhiệt độ cho TBA công cộng phục vụ sinh hoạt
        hs_ms = H.he_so_muc_song(tram_df, ms_df,
                                 ma_tram=(loc if pham_vi == "Một trạm" else None),
                                 loai_loai=(loc if pham_vi == "Từng loại phụ tải" else None),
                                 sl_df=sl_df)
        dung_ms = st.checkbox(
            f"🌡️ Điều chỉnh biến nhiệt độ theo MỨC SỐNG (hệ số bình quân đang chọn: ×{hs_ms['he_so']})",
            value=False, key="ml_dung_ms",
            help="Mức sống cao (nhiều điều hòa) → nhạy với nắng nóng hơn. "
                 "Bật để biến nhiệt độ được nhân với hệ số mức sống bình quân của phạm vi đang mô hình hóa.")

        y_thang = H.y_theo_thang(
            sl_df, ma_tram=(loc if pham_vi == "Một trạm" else None),
            loai_loai=(loc if pham_vi == "Từng loại phụ tải" else None), tram_df=tram_df)
        tt_dung = tt_df.copy()
        if dung_ms and "t_tb" in bien and not tt_dung.empty:
            for cot in ("t_tb", "tt_t_tb", "db_t_tb"):
                if cot in tt_dung.columns:
                    tt_dung[cot] = pd.to_numeric(tt_dung[cot], errors="coerce") * hs_ms["he_so"]
        hop = H.ghep_du_lieu(y_thang, tt_dung, bien) if bien else pd.DataFrame()

        k = st.columns(4)
        k[0].metric("Số kỳ huấn luyện", len(hop))
        k[1].metric("Số biến", len(bien))
        k[2].metric("Kỳ mới nhất",
                    f"{int(hop.nam.max())}-T{int(hop[hop.nam==hop.nam.max()].thang.max()):02d}" if len(hop) else "—")
        k[3].metric("Yêu cầu tối thiểu", "20 kỳ")
        if len(hop) < 20:
            st.warning(f"⚠️ Chỉ có {len(hop)} kỳ — quy định cần tối thiểu 20 kỳ để mô hình đủ tin cậy.")

        if bien and len(hop) >= len(bien) + 2 and st.button("🧠 TỰ HỌC NGAY", type="primary"):
            try:
                m = H.huan_luyen(hop, bien)
                hoc = H.he_so_hieu_chinh_theo_thang(hop, m["resid"])
                st.session_state["ml"] = {"m": m, "hoc": hoc, "hop": hop, "bien": bien}
                ok, msg = H.luu_lich_su(kho, m, f"{pham_vi}: {loc if loc else 'toàn đơn vị'}")
                st.cache_resource.clear()
            except Exception as e:
                st.error(f"❌ Không huấn luyện được: {e}")

        if st.session_state.get("ml"):
            it = st.session_state["ml"]; m, hoc = it["m"], it["hoc"]
            rs = m["regression_statistics"]
            mape_v = R.mape(m)
            st.success(H.tom_tat_hoc(m, hoc))
            a, b2, c2, d2 = st.columns(4)
            a.metric("R² (hệ số xác định)", f"{rs['R Square']:.4f}")
            b2.metric("R² hiệu chỉnh", f"{rs['Adjusted R Square']:.4f}")
            c2.metric("MAPE (sai số mô hình)", f"{mape_v:.2f}%")
            d2.metric("Kiểm định F (Sig.F)", f"{m['anova']['Significance F']:.2e}")

            st.markdown("### 🔬 Hệ số phụ thuộc thời tiết đã học được")
            cd = m["coeff_df"].copy()
            cd["P-value"] = cd["P-value"].apply(lambda v: f"{v:.3e}")
            st.dataframe(cd.rename(columns={"Hệ số": "Yếu tố", "Std Error": "Sai số chuẩn"}),
                         width="stretch", hide_index=True)
            st.caption("✔ = yếu tố có ý nghĩa thống kê (P < 0,05) — dấu dương: làm tăng phụ tải, "
                       "dấu âm: làm giảm phụ tải (ví dụ mưa làm nhà máy đá/gỗ keo nghỉ việc).")
            if dung_ms and "t_tb" in bien:
                st.info(f"🌡️ Đang áp **hệ số mức sống ×{hs_ms['he_so']}** cho biến nhiệt độ "
                        f"({hs_ms['so_tram']} trạm trong phạm vi). Hệ số càng lớn: khu vực có mức sống "
                        f"càng cao → càng nhạy với nắng nóng.")

            with st.expander("📐 ĐO ĐỘ NHẠY NHIỆT THỰC TẾ CỦA TỪNG MỨC SỐNG (để hiệu chỉnh danh mục)"):
                st.caption("Máy đo độ dốc β nhiệt của từng nhóm mức sống từ số liệu quá khứ. "
                           "So sánh cột **β nhiệt đo được** với **Hệ số danh mục** để phát hiện "
                           "danh mục cần sửa (cột Đề xuất).")
                if st.button("📐 ĐO NGAY"):
                    dfn = H.do_nhay_nhiet_theo_muc_song(sl_df, tram_df, tt_df, ms_df)
                    st.session_state["do_nhay"] = dfn
                if st.session_state.get("do_nhay") is not None:
                    dfn = st.session_state["do_nhay"]
                    if dfn.empty:
                        st.warning("Chưa đủ dữ liệu. Cần ít nhất 2 mức sống có trạm và ≥ 3 kỳ số liệu.")
                    else:
                        st.dataframe(dfn, width="stretch", hide_index=True)
                        st.caption("→ Nếu 'Đề xuất' khác xa 'Hệ số danh mục', vào tab 7️⃣ sửa lại "
                                   "hệ số mức sống cho đúng thực tế.")

            with st.expander("📉 Lịch sử tự học (theo dõi sai số giảm dần)"):
                ls = kho.doc_lich_su_mo_hinh()
                if ls.empty:
                    st.info("Chưa có lịch sử.")
                else:
                    st.dataframe(ls[["ngay", "n_ky", "bien", "r2", "mape"]], width="stretch", hide_index=True)
                    st.caption("Mỗi lần tự học, mô hình được lưu lại — càng nhiều tháng số liệu, "
                               "sai số càng giảm.")

            st.divider()
            st.markdown("### 🔮 DỰ BÁO THÁNG N+1")
            nm, th = W.thang_tiep_theo(datetime.now().year, datetime.now().month)
            row_tt = tt_df[(tt_df.nam == nm) & (tt_df.thang == th)]
            tt_n1 = {}
            row_tt = row_tt.copy()
            if dung_ms and "t_tb" in bien and not row_tt.empty:
                for cot in ("t_tb", "tt_t_tb", "db_t_tb"):
                    if cot in row_tt.columns:
                        row_tt[cot] = pd.to_numeric(row_tt[cot], errors="coerce") * hs_ms["he_so"]
            if not row_tt.empty:
                r0 = row_tt.iloc[0]
                for bb in bien:
                    v = None
                    for pre in ("db_", "tt_"):
                        if f"{pre}{bb}" in r0.index and pd.notna(r0.get(f"{pre}{bb}")):
                            v = float(r0[f"{pre}{bb}"]); break
                    tt_n1[bb] = v
            if not row_tt.empty:
                st.info(f"Đã có thời tiết tháng {th}/{nm} trong kho (nguồn: {r0.get('nguon','—')}).")
            else:
                st.warning(f"Chưa có thời tiết tháng {th}/{nm}. Vào tab 3️⃣ bấm **LẤY DỰ BÁO THÁNG N+1** trước.")
                if st.button("🔮 Lấy dự báo thời tiết N+1 ngay"):
                    try:
                        kq = W.uoc_luong_thang(nm, th)
                        kho.luu_thoi_tiet([{"nam": nm, "thang": th, "db_t_max": kq.get("t_max"),
                                            "db_t_min": kq.get("t_min"), "db_t_tb": kq.get("t_tb"),
                                            "db_gio_nang": kq.get("gio_nang"), "db_luong_mua": kq.get("luong_mua"),
                                            "db_gio_mua": kq.get("gio_mua"), "nguon": kq.get("nguon"),
                                            "nguoi_nhap": nguoi_nhap}])
                        st.cache_resource.clear(); st.rerun()
                    except Exception as e:
                        st.error(f"❌ {e}")

            st.markdown("**Kiểm tra / điều chỉnh số liệu thời tiết dùng để dự báo:**")
            cols = st.columns(min(len(bien), 4) or 1)
            xs = {}
            for i, bb in enumerate(bien):
                xs[bb] = cols[i % len(cols)].number_input(H.BIEN_THOI_TIET[bb],
                                                          value=float(tt_n1.get(bb) or 0.0), key=f"ttn_{bb}")
            if st.button("🔮 TÍNH DỰ BÁO THÁNG N+1", type="primary"):
                try:
                    kq = H.du_bao_thang_toi(m, xs, th, hoc)
                    st.session_state["ml_kq"] = kq
                except Exception as e:
                    st.error(f"❌ {e}")
            if st.session_state.get("ml_kq"):
                kq = st.session_state["ml_kq"]
                a, b2, c2 = st.columns(3)
                a.metric("ĐIỆN THƯƠNG PHẨM DỰ BÁO", f"{kq['Y_du_bao']:,.0f} kWh")
                b2.metric("Trước hiệu chỉnh tự học", f"{kq['Y_truoc_hieu_chinh']:,.0f}")
                c2.metric("Khoảng tin cậy 95%", f"{kq['can_duoi']:,.0f} → {kq['can_tren']:,.0f}")
                st.info(f"📅 **Dự báo cho tháng {kq['thang']}/{nm}** — dùng thời tiết dự báo, "
                        f"hệ số tự học tháng {kq['thang']} = ×{kq['he_so_tu_hoc']:.4f}")
                if mape_v <= 1.5:
                    st.success(f"✅ Kiểm soát sai số ĐẠT: MAPE mô hình {mape_v:.2f}% ≤ ±1,5% theo quy định.")
                else:
                    st.error(f"❌ MAPE {mape_v:.2f}% > ±1,5% — cần bổ sung số liệu thực tế để máy tự học thêm.")

# ══════════════════════════════════════════════════ 5 — ĐỐI CHỨNG
with t5:
    st.subheader("Dự báo bằng các phương pháp thống kê khác (đối chứng)")
    if sl_df.empty:
        st.warning("Chưa có số liệu.")
    else:
        c = st.columns([2, 2, 2, 1, 1])
        ma = c[0].selectbox("Trạm", sorted(sl_df.ma_tram.unique()), key="d_tram")
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="d_ct",
                            format_func=lambda x: "Điện thương phẩm (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="d_pp", format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 24, 3, key="d_sok")
        stw = c[4].number_input("Cửa sổ TB", 2, 12, 3, key="d_st")
        d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
        if len(d) < 3:
            st.info("Chưa đủ số liệu.")
        else:
            mv = C.danh_gia(C._chuan_hoa(d, ct), ct, pp, int(stw))
            kq = C.du_bao_tram(d, ct, pp, int(sok), int(stw))
            k = st.columns(3)
            k[0].metric("Số kỳ", len(d)); k[1].metric("MAPE", "—" if pd.isna(mv) else f"{mv:.2f}%")
            k[2].metric("Phương pháp", C.PHUONG_PHAP[pp])
            kq2 = kq.copy(); kq2["Kỳ"] = kq2.nam.astype(str) + "-T" + kq2.thang.astype(str).str.zfill(2)
            st.dataframe(kq2[["Kỳ", "gia_tri_du_bao"]].rename(columns={"gia_tri_du_bao": "Dự báo"}),
                         width="stretch", hide_index=True)
            st.markdown("**Ngoại suy hàm mũ:** " + ", ".join(f"{v:,.1f}" for v in R.ngoai_suy_ham_mu(d[ct].values, int(sok))))
            st.line_chart(d.set_index(d.nam.astype(str) + "-T" + d.thang.astype(str).str.zfill(2))[ct])

# ══════════════════════════════════════════════════ 6
with t6:
    st.subheader("Dự báo tổng hợp nhiều trạm")
    if sl_df.empty:
        st.warning("Chưa có số liệu.")
    else:
        c = st.columns([3, 2, 2, 1])
        ds = c[0].multiselect("Trạm", sorted(sl_df.ma_tram.unique()), default=sorted(sl_df.ma_tram.unique())[:5])
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="th_ct",
                            format_func=lambda x: "kWh" if x == "san_luong_kwh" else "kW")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="th_pp", format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 12, 3, key="th_sok")
        rows, tong = [], {}
        for ma in ds:
            d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
            if len(d) < 3:
                rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None, "Ghi chú": "chưa đủ số liệu"}); continue
            try:
                f = C.du_bao_tram(d, ct, pp, int(sok), 3)
                mv = C.danh_gia(C._chuan_hoa(d, ct), ct, pp)
                rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": round(f.gia_tri_du_bao.iloc[0], 1),
                             "MAPE (%)": None if pd.isna(mv) else round(mv, 2), "Ghi chú": C.PHUONG_PHAP[pp]})
                for r in f.itertuples():
                    tong[(r.nam, r.thang)] = tong.get((r.nam, r.thang), 0) + r.gia_tri_du_bao
            except Exception as e:
                rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None, "Ghi chú": f"lỗi: {e}"})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        if tong:
            tf = pd.DataFrame([{"Kỳ": f"{n}-T{t2:02d}", "Tổng": round(v, 1)} for (n, t2), v in sorted(tong.items())])
            st.markdown("**Tổng hợp:**"); st.dataframe(tf, width="stretch", hide_index=True)

# ══════════════════════════════════════════════════ 7 — DANH MỤC
with t7:
    st.subheader("Danh mục trạm biến áp & Loại phụ tải")
    st.markdown("**A. Nhập danh mục trạm từ Excel** (nhanh, dùng cho hàng trăm trạm)")
    ten_ms_map = dict(zip(ms_df.ma_ms, ms_df.ten_ms)) if not ms_df.empty else {}
    mau_t = pd.DataFrame({
        "ma_tram": ["T01", "T02", "T03"], "ten_tram": ["TBA Thị trấn 1", "TBA Luận Thành", "TBA Xuân Lễ"],
        "dia_ban": ["Thị trấn Thường Xuân", "Xã Luận Thành", "Xã Xuân Lễ"],
        "loai_phu_tai": ["Sinh hoạt", "Sản xuất gỗ, cây keo", "Sản xuất đá"],
        "ma_muc_song": ["Cao", "TB", "Thap"], "ghi_chu": ["", "", ""]})
    huong_dan = pd.DataFrame({
        "CỘT": ["ma_tram", "ten_tram", "dia_ban", "loai_phu_tai", "ma_muc_song", "ghi_chu"],
        "BẮT BUỘC": ["Có", "Có", "Không", "Không", "Không", "Không"],
        "GHI CHÚ": ["Mã trạm, không trùng", "Tên trạm", "Xã/thị trấn",
                    "Phải khớp tên trong sheet LoaiPhuTai",
                    "Chọn mã trong sheet MucSong (áp dụng cho TBA công cộng phục vụ sinh hoạt)", ""]})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        mau_t.to_excel(w, index=False, sheet_name="DanhMucTram")
        huong_dan.to_excel(w, index=False, sheet_name="HuongDan")
        loai_df.to_excel(w, index=False, sheet_name="LoaiPhuTai")
        ms_df.to_excel(w, index=False, sheet_name="MucSong")
    st.download_button("⬇️ Tải file mẫu danh mục trạm", buf.getvalue(), "mau_danh_muc_tram.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    up = st.file_uploader("Chọn file danh mục trạm (.xlsx)", type=["xlsx", "xls"], key="up_tram")
    if up is not None:
        try:
            xl = pd.read_excel(up, sheet_name=0)
            xl.columns = [str(c).strip().lower() for c in xl.columns]
            thieu = [c for c in ("ma_tram", "ten_tram") if c not in xl.columns]
            if thieu:
                st.error("❌ Thiếu cột: " + ", ".join(thieu))
            else:
                st.dataframe(xl, width="stretch", hide_index=True)
                if st.button("💾 LƯU DANH MỤC TRẠM", type="primary"):
                    okn = 0; loi = []
                    for i, r in xl.iterrows():
                        o, msg = kho.them_tram(str(r["ma_tram"]).strip(), str(r["ten_tram"]).strip(),
                                               str(r.get("dia_ban", "") or ""),
                                               str(r.get("loai_phu_tai", "") or ""),
                                               str(r.get("ghi_chu", "") or ""),
                                               str(r.get("ma_muc_song", r.get("muc_song", "")) or ""))
                        okn += 1 if o else 0
                        if not o: loi.append(f"dòng {i+2}: {msg}")
                    st.success(f"✅ Đã lưu {okn}/{len(xl)} trạm.") if okn else st.error("❌ Không lưu được.")
                    if loi: st.warning("; ".join(loi[:5]))
                    st.cache_resource.clear()
        except Exception as e:
            st.error(f"❌ {e}")

    st.divider()
    st.markdown("**B. Thêm/sửa một trạm**")
    with st.form("f_tram", clear_on_submit=True):
        c = st.columns([1, 2, 2, 2])
        ma = c[0].text_input("Mã trạm *", placeholder="T01")
        ten = c[1].text_input("Tên trạm *")
        db = c[2].text_input("Địa bàn (xã/thị trấn)")
        lp = c[3].selectbox("Loại phụ tải", loai_df.ten_loai.tolist())
        c2 = st.columns([2, 2])
        ms_chon = c2[0].selectbox("Mức sống (dùng cho TBA công cộng phục vụ sinh hoạt)",
                                  [""] + ms_df.ma_ms.tolist(), key="f_ms",
                                  format_func=lambda m: "(không áp dụng)" if m == "" else ten_ms_map.get(m, m))
        gc = c2[1].text_input("Ghi chú")
        gui = st.form_submit_button("💾 LƯU TRẠM", type="primary")
    if gui:
        tb(*kho.them_tram(ma, ten, db, lp, gc, ms_chon))
        st.cache_resource.clear()

    if not tram_df.empty:
        st.dataframe(tram_df, width="stretch", hide_index=True)
        cx = st.columns([3, 1])
        xoa = cx[0].selectbox("Chọn trạm cần xóa", tram_df.ma_tram, key="x_tram")
        if cx[1].button("🗑️ XÓA TRẠM"):
            tb(*kho.xoa_tram(xoa)); st.cache_resource.clear(); st.rerun()

    st.divider()
    st.markdown("**C. Quản lý LOẠI PHỤ TẢI (mở rộng được — thêm ngành nghề đặc thù)**")
    st.caption("Hệ số ảnh hưởng: **nhiệt độ** (1,0 = rất nhạy với nắng nóng, 0,2 = ít nhạy) và "
               "**mưa** (dương = mưa làm tăng, âm = mưa làm GIẢM như khai thác đá, chế biến gỗ keo).")
    with st.form("f_loai", clear_on_submit=False):
        c = st.columns([1, 2, 1, 1, 1])
        lma = c[0].text_input("Mã loại *", placeholder="BT")
        lten = c[1].text_input("Tên loại *", placeholder="Bia, thuốc lá")
        lnh = c[2].number_input("Hệ số nhiệt", -2.0, 2.0, 0.5, 0.05)
        lmu = c[3].number_input("Hệ số mưa", -2.0, 2.0, 0.3, 0.05)
        ltt = c[4].number_input("Thứ tự", 1, 99, 50)
        gui2 = st.form_submit_button("💾 LƯU LOẠI PHỤ TẢI", type="primary")
    if gui2:
        if not lma or not lten:
            st.error("❌ Cần nhập Mã loại và Tên loại.")
        else:
            tb(*kho.luu_loai_pt([{"ma_loai": lma.strip(), "ten_loai": lten.strip(),
                                  "he_so_nhiet": lnh, "he_so_mua": lmu, "thu_tu": int(ltt)}])[:2])
            st.cache_resource.clear()
    st.dataframe(loai_df, width="stretch", hide_index=True)
    cxx = st.columns([3, 1])
    lx = cxx[0].selectbox("Chọn loại cần xóa", loai_df.ma_loai, key="x_loai")
    if cxx[1].button("🗑️ XÓA LOẠI"):
        tb(*kho.xoa_loai_pt(lx)); st.cache_resource.clear(); st.rerun()

    st.divider()
    st.markdown("**D. Quản lý MỨC SỐNG (điều chỉnh hệ số nhạy nhiệt độ)**")
    st.caption("Áp dụng cho **trạm biến áp công cộng phục vụ sinh hoạt**. "
               "Hệ số nhiệt độ: **1,30** = khu vực mức sống cao (nhiều điều hòa, nắng nóng làm điện tăng mạnh); "
               "**0,60** = khu vực khó khăn (chủ yếu quạt, tăng ít). "
               "Dùng công cụ 📐 ở tab 4️⃣ để đo hệ số thực tế rồi chỉnh lại cho đúng.")
    with st.form("f_ms", clear_on_submit=False):
        c = st.columns([1, 3, 1, 1])
        mma = c[0].text_input("Mã mức sống *", placeholder="Cao")
        mten = c[1].text_input("Tên mức sống *", placeholder="Cao (đô thị, thị trấn)")
        mhs = c[2].number_input("Hệ số nhiệt độ", 0.1, 3.0, 1.0, 0.05)
        mtt = c[3].number_input("Thứ tự", 1, 99, 50)
        gui3 = st.form_submit_button("💾 LƯU MỨC SỐNG", type="primary")
    if gui3:
        if not mma or not mten:
            st.error("❌ Cần nhập Mã và Tên mức sống.")
        else:
            tb(*kho.luu_muc_song([{"ma_ms": mma.strip(), "ten_ms": mten.strip(),
                                   "he_so_nhiet": mhs, "thu_tu": int(mtt)}])[:2])
            st.cache_resource.clear()
    st.dataframe(ms_df, width="stretch", hide_index=True)
    cxx2 = st.columns([3, 1])
    mx = cxx2[0].selectbox("Chọn mức sống cần xóa", ms_df.ma_ms, key="x_ms")
    if cxx2[1].button("🗑️ XÓA MỨC SỐNG"):
        tb(*kho.xoa_muc_song(mx)); st.cache_resource.clear(); st.rerun()

# ══════════════════════════════════════════════════ 8
with t8:
    st.subheader("Xuất toàn bộ dữ liệu")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        if not sl_df.empty: sl_df.to_excel(w, index=False, sheet_name="SoLieuPhuTai")
        if not tram_df.empty: tram_df.to_excel(w, index=False, sheet_name="DanhMucTram")
        if not tt_df.empty: tt_df.to_excel(w, index=False, sheet_name="ThoiTiet")
        if not loai_df.empty: loai_df.to_excel(w, index=False, sheet_name="LoaiPhuTai")
        ls = kho.doc_lich_su_mo_hinh()
        if not ls.empty: ls.to_excel(w, index=False, sheet_name="LichSuMoHinh")
    st.download_button("⬇️ Tải toàn bộ dữ liệu (Excel 5 sheet)", buf.getvalue(),
                       f"du_lieu_du_bao_{datetime.now():%Y%m%d}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption(f"CSDL: {'Supabase (đám mây)' if ONLINE else 'SQLite cục bộ'}")
