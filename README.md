# ⚡ Hệ thống Nhập số liệu & Dự báo Phụ tải Điện năng

Chương trình quản lý số liệu phụ tải điện theo trạm biến áp và dự báo phụ tải các tháng tới.

## Tính năng

- **Nhập số liệu** theo trạm / tháng: sản lượng (kWh), công suất cực đại (kW), ghi chú, người nhập
- **Nhập hàng loạt từ Excel** (có file mẫu tải về)
- **4 phương pháp dự báo**: Trung bình động · Hồi quy xu thế · Tăng trưởng cùng kỳ · Mùa vụ + xu thế
- **Kiểm định sai số MAPE** — biết ngay kết quả dự báo có đáng tin hay không
- **Dự báo tổng hợp nhiều trạm** thành tổng phụ tải toàn khu vực
- **Xuất Excel** mọi bảng số liệu và kết quả dự báo
- **Nhiều người dùng đồng thời** (khi cấu hình Supabase)

## Lưu trữ dữ liệu — 2 chế độ

| Chế độ | Khi nào | Ưu điểm |
|---|---|---|
| **ONLINE** (Supabase) | Có `SUPABASE_URL` + `SUPABASE_KEY` trong Secrets | Nhiều người dùng chung, dữ liệu bền vững trên đám mây |
| **OFFLINE** (SQLite) | Không khai báo gì | Chạy được ngay, không cần mạng, lưu file `phu_tai.db` |

App tự nhận biết chế độ và hiển thị ở sidebar (khung xanh = ONLINE, khung vàng = OFFLINE).

**Chống trùng khi nhiều người nhập cùng lúc:** khóa duy nhất `(ma_tram, nam, thang)` + UPSERT —
người nhập sau ghi đè, không sinh dòng trùng.

## Chạy trên máy tính

```bash
pip install -r requirements.txt
streamlit run du_bao_phu_tai.py
```

## Triển khai online (Streamlit Community Cloud)

1. **Supabase**: tạo project miễn phí → SQL Editor → chạy `supabase_schema.sql` → lấy `Project URL` và `API key`
2. **GitHub**: đẩy repo này lên GitHub
3. **Streamlit Cloud**: [share.streamlit.io](https://share.streamlit.io) → New app → chọn repo → chọn `du_bao_phu_tai.py`
4. **Settings → Secrets**, dán:

```toml
SUPABASE_URL = "https://xxxxx.supabase.co"
SUPABASE_KEY = "khoa-bi-mat"
```

5. Gửi link `https://<ten-app>.streamlit.app` cho người dùng.

## Cấu trúc mã nguồn

| File | Vai trò |
|---|---|
| `du_bao_phu_tai.py` | Giao diện Streamlit (6 tab) |
| `data_layer.py` | Tầng lưu trữ: `SupabaseBackend` / `SQLiteBackend` |
| `core_du_bao.py` | Thuật toán dự báo + kiểm định MAPE |
| `supabase_schema.sql` | Tạo bảng trên Supabase |

## Ghi chú kỹ thuật

- Mọi thao tác ghi đều trả về thông báo **thành công (xanh)** hoặc **lỗi (đỏ)** kèm chi tiết — không có thao tác nào "im lặng".
- Nếu mất kết nối Supabase, app tự chuyển sang lưu cục bộ và cảnh báo rõ ràng.
- File `phu_tai.db` và `.streamlit/secrets.toml` **không được đưa lên Git** (đã có `.gitignore`).
