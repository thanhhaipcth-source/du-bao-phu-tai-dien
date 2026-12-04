"""
HỆ THỐNG NHẬP SỐ LIỆU & DỰ BÁO PHỤ TẢI ĐIỆN NĂNG — BẢN ONLINE NHIỀU NGƯỜI DÙNG
==============================================================================
Chạy trên máy :  streamlit run du_bao_phu_tai.py
Triển khai web:  đẩy lên GitHub -> Streamlit Community Cloud (xem HUONG_DAN)

Lưu trữ:
  • Nếu có SUPABASE_URL + SUPABASE_KEY (trong secrets)  -> ONLINE, nhiều người dùng chung.
  • Nếu không có                                        -> OFFLINE, lưu SQLite cục bộ.
  App tự nhận biết và hiển thị chế độ đang chạy ở sidebar.

Chống trùng khi nhiều người nhập cùng lúc: khóa duy nhất (ma_tram, nam, thang)
+ UPSERT -> người nhập sau ghi đè, KHÔNG sinh dòng trùng.
"""

import io
from datetime import datetime

import pandas as pd
import streamlit as st

import core_du_bao as C
import data_layer as DL

st.set_page_config(page_title="Dự báo Phụ tải Điện năng", page_icon="⚡", layout="wide")

# ────────────────────────────────────────────────── kết nối kho dữ liệu (có cache)
@st.cache_resource(show_spinner="Đang kết nối kho dữ liệu...")
def _kho():
    try:
        secrets = st.secrets
    except Exception:
        secrets = None
    return DL.lay_backend(secrets)


kho, che_do = _kho()
ONLINE = isinstance(kho, DL.SupabaseBackend)

st.title("⚡ NHẬP SỐ LIỆU & DỰ BÁO PHỤ TẢI ĐIỆN NĂNG")
st.caption("Theo trạm biến áp • 4 phương pháp dự báo • Kiểm định sai số MAPE • Nhiều người dùng")

with st.sidebar:
    if ONLINE:
        st.success("🌐 ĐANG CHẠY ONLINE\n\n" + che_do)
    else:
        st.warning("💾 ĐANG CHẠY OFFLINE\n\n" + che_do)
    nguoi_nhap = st.text_input("👤 Người nhập", value="", placeholder="Họ và tên của bạn")
    st.divider()
    tram_df = kho.doc_tram()
    sl_df = kho.doc_so_lieu()
    st.metric("Số trạm", len(tram_df))
    st.metric("Số dòng số liệu", len(sl_df))
    if not sl_df.empty:
        ky = f"{int(sl_df.nam.max())}-T{int(sl_df[sl_df.nam == sl_df.nam.max()].thang.max()):02d}"
        st.metric("Kỳ mới nhất", ky)
    st.divider()
    st.caption(f"Kho dữ liệu: {kho.ten}")
    if st.button("🔄 Tải lại dữ liệu"):
        st.cache_resource.clear()
        st.rerun()

TABS = ["1️⃣ Nhập số liệu", "2️⃣ Nhập từ Excel", "3️⃣ Dự báo",
        "4️⃣ Tổng hợp nhiều trạm", "5️⃣ Danh mục trạm", "6️⃣ Xuất dữ liệu"]
t1, t2, t3, t4, t5, t6 = st.tabs(TABS)

# ══════════════════════════════════════════════════════ 1. NHẬP SỐ LIỆU
with t1:
    st.subheader("Nhập số liệu phụ tải theo tháng")
    if tram_df.empty:
        st.warning("Chưa có trạm nào. Vào tab **5️⃣ Danh mục trạm** để thêm trạm trước.")
    else:
        c = st.columns([2, 1, 1])
        nhan = (tram_df.ma_tram + " — " + tram_df.ten_tram).tolist()
        chon = c[0].selectbox("Trạm biến áp", nhan, key="n_tram")
        ma = chon.split(" — ")[0]
        nam = c[1].number_input("Năm", 2000, 2100, datetime.now().year, key="n_nam")
        thang = c[2].selectbox("Tháng", list(range(1, 13)),
                               index=datetime.now().month - 1, key="n_thang")

        with st.form("f_nhap"):
            a, b, cc = st.columns(3)
            kwh = a.number_input("Sản lượng (kWh)", min_value=0.0, value=0.0, step=1000.0, format="%.1f")
            pmax = b.number_input("Công suất cực đại (kW)", min_value=0.0, value=0.0, step=10.0, format="%.1f")
            gc = cc.text_input("Ghi chú")
            gui = st.form_submit_button("💾 LƯU SỐ LIỆU", type="primary", width="stretch")

        if gui:
            if kwh <= 0 and pmax <= 0:
                st.error("❌ Chưa nhập số liệu: cần ít nhất Sản lượng (kWh) hoặc Pmax (kW) lớn hơn 0.")
            else:
                ok, msg, _ = kho.luu_so_lieu([{
                    "ma_tram": ma, "nam": nam, "thang": thang,
                    "san_luong_kwh": kwh or None, "p_max_kw": pmax or None,
                    "ghi_chu": gc, "nguoi_nhap": nguoi_nhap}])
                (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)
                if ok:
                    st.info(f"**{ma}** • kỳ **{thang}/{nam}** • {kwh:,.0f} kWh"
                            + (f" • {pmax:,.1f} kW" if pmax else "")
                            + (f" • người nhập: {nguoi_nhap}" if nguoi_nhap else ""))

        st.divider()
        st.markdown("**Số liệu đã có của trạm này:**")
        d = sl_df[sl_df.ma_tram == ma] if not sl_df.empty else pd.DataFrame()
        if d.empty:
            st.info("Trạm này chưa có số liệu.")
        else:
            hien = d[["nam", "thang", "san_luong_kwh", "p_max_kw", "nguoi_nhap", "updated_at"]] \
                .sort_values(["nam", "thang"])
            st.dataframe(hien, width="stretch", hide_index=True)
            st.caption(f"Tổng {len(hien)} kỳ • trung bình {hien.san_luong_kwh.mean():,.0f} kWh/tháng")

# ══════════════════════════════════════════════════════ 2. NHẬP EXCEL
with t2:
    st.subheader("Nhập nhiều dòng từ file Excel")
    st.markdown("Cột bắt buộc: `ma_tram`, `nam`, `thang`. "
                "Tùy chọn: `san_luong_kwh`, `p_max_kw`, `ghi_chu`.")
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
                                "ma_tram": str(r["ma_tram"]).strip(), "nam": int(r["nam"]),
                                "thang": int(r["thang"]),
                                "san_luong_kwh": float(r["san_luong_kwh"]) if "san_luong_kwh" in xl.columns and pd.notna(r["san_luong_kwh"]) else None,
                                "p_max_kw": float(r["p_max_kw"]) if "p_max_kw" in xl.columns and pd.notna(r["p_max_kw"]) else None,
                                "ghi_chu": str(r.get("ghi_chu", "") or ""), "nguoi_nhap": nguoi_nhap})
                        except Exception as e:
                            loi.append(f"dòng {i + 2}: {e}")
                    co = set(tram_df.ma_tram) if not tram_df.empty else set()
                    thieu_tram = sorted({r["ma_tram"] for r in recs} - co)
                    if thieu_tram:
                        st.error("❌ Mã trạm chưa có trong danh mục (vào tab 5 thêm trước): "
                                 + ", ".join(thieu_tram))
                    elif recs:
                        ok, msg, _ = kho.luu_so_lieu(recs)
                        (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)
                        if loi:
                            st.warning("Dòng bị bỏ qua: " + "; ".join(loi[:5]))
        except Exception as e:
            st.error(f"❌ Không đọc được file: {e}")

# ══════════════════════════════════════════════════════ 3. DỰ BÁO
with t3:
    st.subheader("Dự báo phụ tải các tháng tới")
    if sl_df.empty:
        st.warning("Chưa có số liệu. Nhập ở tab 1️⃣ hoặc 2️⃣ trước.")
    else:
        c = st.columns([2, 2, 2, 1, 1])
        ma = c[0].selectbox("Trạm biến áp", sorted(sl_df.ma_tram.unique()), key="d_tram")
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="d_ct",
                            format_func=lambda x: "Sản lượng (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="d_pp",
                            format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 24, 3, key="d_sok")
        stw = c[4].number_input("Cửa sổ TB", 2, 12, 3, key="d_st")

        d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
        if len(d) < 2:
            st.info("Chưa đủ số liệu để dự báo (cần ≥ 2 kỳ có giá trị).")
        else:
            mape = C.danh_gia(C._chuan_hoa(d, ct), ct, pp, int(stw))
            kq = C.du_bao_tram(d, ct, pp, int(sok), int(stw))
            k = st.columns(3)
            k[0].metric("Số kỳ lịch sử", len(d))
            k[1].metric("MAPE kiểm định", "—" if pd.isna(mape) else f"{mape:.2f}%",
                        help="Sai số % bình quân khi dự báo lại các kỳ đã biết")
            k[2].metric("Phương pháp", C.PHUONG_PHAP[pp])
            if not pd.isna(mape):
                if mape <= 5:
                    st.success(f"✅ Sai số thấp ({mape:.2f}%) — rất đáng tin cậy.")
                elif mape <= 10:
                    st.warning(f"⚠️ Sai số trung bình ({mape:.2f}%) — nên đối chiếu thêm.")
                else:
                    st.error(f"❌ Sai số cao ({mape:.2f}%) — cần thêm số liệu hoặc đổi phương pháp.")

            kq2 = kq.copy()
            kq2["Kỳ"] = kq2.nam.astype(str) + "-T" + kq2.thang.astype(str).str.zfill(2)
            st.markdown(f"**Kết quả dự báo {sok} tháng tới:**")
            st.dataframe(kq2[["Kỳ", "gia_tri_du_bao"]].rename(columns={"gia_tri_du_bao": "Giá trị dự báo"}),
                         width="stretch", hide_index=True)

            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as w:
                kq.to_excel(w, index=False, sheet_name="DuBao")
                d[["nam", "thang", ct]].to_excel(w, index=False, sheet_name="LichSu")
            st.download_button("⬇️ Tải kết quả dự báo (Excel)", buf.getvalue(), f"dubao_{ma}.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

            st.markdown("**Diễn biến lịch sử:**")
            st.line_chart(d.set_index(d.nam.astype(str) + "-T" + d.thang.astype(str).str.zfill(2))[ct])

            with st.expander("So sánh nhanh 4 phương pháp"):
                rows = []
                for kk, ten in C.PHUONG_PHAP.items():
                    try:
                        m = C.danh_gia(C._chuan_hoa(d, ct), ct, kk, int(stw))
                        f = C.du_bao_tram(d, ct, kk, 1, int(stw)).gia_tri_du_bao.iloc[0]
                        rows.append({"Phương pháp": ten, "Dự báo kỳ tới": round(f, 1),
                                     "MAPE (%)": None if pd.isna(m) else round(m, 2)})
                    except Exception as e:
                        rows.append({"Phương pháp": ten, "Dự báo kỳ tới": None, "MAPE (%)": f"lỗi: {e}"})
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

# ══════════════════════════════════════════════════════ 4. TỔNG HỢP
with t4:
    st.subheader("Dự báo tổng hợp nhiều trạm cùng lúc")
    if sl_df.empty:
        st.warning("Chưa có số liệu.")
    else:
        c = st.columns([2, 2, 3, 1])
        ds_tram_chon = c[0].multiselect("Chọn các trạm", sorted(sl_df.ma_tram.unique()),
                                        default=sorted(sl_df.ma_tram.unique())[:5])
        ct = c[1].selectbox("Chỉ tiêu", ["san_luong_kwh", "p_max_kw"], key="th_ct",
                            format_func=lambda x: "Sản lượng (kWh)" if x == "san_luong_kwh" else "Pmax (kW)")
        pp = c[2].selectbox("Phương pháp", list(C.PHUONG_PHAP), key="th_pp",
                            format_func=lambda k: C.PHUONG_PHAP[k])
        sok = c[3].number_input("Số tháng", 1, 12, 3, key="th_sok")

        if not ds_tram_chon:
            st.info("Hãy chọn ít nhất 1 trạm.")
        else:
            rows, tong = [], {}
            for ma in ds_tram_chon:
                d = sl_df[sl_df.ma_tram == ma].dropna(subset=[ct])
                if len(d) < 2:
                    rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None, "MAPE (%)": None,
                                 "Ghi chú": "chưa đủ số liệu"})
                    continue
                try:
                    f = C.du_bao_tram(d, ct, pp, int(sok), 3)
                    m = C.danh_gia(C._chuan_hoa(d, ct), ct, pp)
                    rows.append({"Trạm": ma, "Số kỳ": len(d),
                                 "Dự báo kỳ tới": round(f.gia_tri_du_bao.iloc[0], 1),
                                 "MAPE (%)": None if pd.isna(m) else round(m, 2),
                                 "Ghi chú": C.PHUONG_PHAP[pp]})
                    for r in f.itertuples():
                        tong[(r.nam, r.thang)] = tong.get((r.nam, r.thang), 0) + r.gia_tri_du_bao
                except Exception as e:
                    rows.append({"Trạm": ma, "Số kỳ": len(d), "Dự báo kỳ tới": None,
                                 "MAPE (%)": None, "Ghi chú": f"lỗi: {e}"})
            st.markdown("**Kết quả từng trạm:**")
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            if tong:
                st.markdown("**Tổng dự báo toàn bộ các trạm đã chọn:**")
                tf = pd.DataFrame([{"Kỳ": f"{n}-T{th:02d}", "Tổng dự báo": round(v, 1)}
                                   for (n, th), v in sorted(tong.items())])
                st.dataframe(tf, width="stretch", hide_index=True)
                buf = io.BytesIO()
                with pd.ExcelWriter(buf, engine="openpyxl") as w:
                    pd.DataFrame(rows).to_excel(w, index=False, sheet_name="TheoTram")
                    tf.to_excel(w, index=False, sheet_name="TongHop")
                st.download_button("⬇️ Tải báo cáo tổng hợp (Excel)", buf.getvalue(),
                                   "dubao_tonghop.xlsx",
                                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ══════════════════════════════════════════════════════ 5. DANH MỤC TRẠM
with t5:
    st.subheader("Danh mục trạm biến áp")
    with st.form("f_tram", clear_on_submit=True):
        c = st.columns([1, 2, 2, 2])
        ma = c[0].text_input("Mã trạm *", placeholder="T01")
        ten = c[1].text_input("Tên trạm *", placeholder="TBA Thị trấn 1")
        db = c[2].text_input("Địa bàn (xã/thị trấn)")
        loai = c[3].text_input("Loại phụ tải (Sinh hoạt/Sản xuất/…)")
        gc = st.text_input("Ghi chú")
        gui = st.form_submit_button("💾 LƯU TRẠM", type="primary")
    if gui:
        ok, msg = kho.them_tram(ma, ten, db, loai, gc)
        (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)
        if ok:
            st.cache_resource.clear()

    if not tram_df.empty:
        st.markdown("**Danh mục hiện có:**")
        st.dataframe(tram_df, width="stretch", hide_index=True)
        st.divider()
        chon_xoa = st.selectbox("Chọn trạm cần xóa", tram_df.ma_tram, key="x_tram")
        st.caption("⚠️ Xóa trạm sẽ xóa toàn bộ số liệu của trạm đó.")
        if st.button("🗑️ XÓA TRẠM"):
            ok, msg = kho.xoa_tram(chon_xoa)
            (st.success if ok else st.error)(("✅ " if ok else "❌ ") + msg)
            if ok:
                st.cache_resource.clear()
                st.rerun()

# ══════════════════════════════════════════════════════ 6. XUẤT DỮ LIỆU
with t6:
    st.subheader("Xuất toàn bộ dữ liệu")
    if sl_df.empty:
        st.info("Chưa có dữ liệu để xuất.")
    else:
        st.caption(f"Đang có {len(sl_df)} dòng số liệu của {sl_df.ma_tram.nunique()} trạm.")
        st.dataframe(sl_df, width="stretch", hide_index=True)
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            sl_df.to_excel(w, index=False, sheet_name="SoLieu")
            tram_df.to_excel(w, index=False, sheet_name="DanhMucTram")
        st.download_button("⬇️ Tải toàn bộ số liệu (Excel)", buf.getvalue(),
                           f"so_lieu_phu_tai_{datetime.now():%Y%m%d}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.divider()
        if ONLINE:
            st.info("Dữ liệu đang lưu trên Supabase nên đã được sao lưu tự động trên đám mây.")
        else:
            st.warning("Đang chạy chế độ cục bộ. Khai báo Supabase trong secrets để dùng chung online.")
