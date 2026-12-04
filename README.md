# ⚡ Hệ thống Nhập số liệu & Dự báo Phụ tải Điện năng

Chương trình quản lý số liệu phụ tải điện theo trạm biến áp và dự báo phụ tải các tháng tới.

## Tính năng

- **HỒI QUY ĐA BIẾN theo đúng Hướng dẫn nghiệp vụ EVNNPC** — mô hình `Yi = β0 + β1·X1i + … + βk·Xki + Ui`
  với đầy đủ **Regression Statistics**, **ANOVA (kiểm định F)**, **Coefficients (t Stat, P-value, khoảng tin cậy 95%)**,
  sinh **phương trình dự báo**, **khoảng tin cậy dự báo** và **kiểm soát sai số bắt buộc ±1,5%**
- **Biến kinh tế – xã hội** theo tháng: GDP/GRDP, tổng số khách hàng, nhiệt độ TB, CDD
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
| `core_du_bao.py` | 4 phương pháp dự báo đối chứng + MAPE |
| `regression.py` | Hồi quy đa biến + toàn bộ bảng thống kê (tự cài hàm beta bất toàn, không cần scipy) |
| `supabase_schema.sql` | Tạo bảng trên Supabase |

## Phương pháp dự báo theo EVNNPC.KD/QT.05 (Phần VIII)

| Nhóm khách hàng | Phương pháp |
|---|---|
| Nhóm 1 — ≥ 1 triệu kWh/năm | Dự báo **trực tiếp** (làm việc với cơ sở, phối hợp Sở Công Thương) |
| Nhóm 2 — < 1 triệu kWh/năm | **Hồi quy đa biến** (tuyến tính bội), kết hợp đối chứng ngoại suy / tăng trưởng / mùa vụ |

**Yêu cầu kỹ thuật:** tối thiểu **20–24 kỳ quan sát**; biến X phải có ý nghĩa thống kê (P < 0,05);
mô hình phải có ý nghĩa qua kiểm định F (Significance F < 0,05); **sai số trong dải ±1,5%**;
cập nhật kết quả lên phần mềm **trước ngày 25 hằng tháng**.

> Hàm thống kê trong `regression.py` đã được **kiểm chứng khớp chính xác** với số liệu công bố
> trong tài liệu EVNNPC (t = 8,602 → P = 1,34E-07; t = 12,067 → P = 9,24E-10;
> F = 2.789,98 → Significance F = 3,9923E-22; t tới hạn 95% với df=17 = 2,1098).

## Ghi chú kỹ thuật

- Mọi thao tác ghi đều trả về thông báo **thành công (xanh)** hoặc **lỗi (đỏ)** kèm chi tiết — không có thao tác nào "im lặng".
- Nếu mất kết nối Supabase, app tự chuyển sang lưu cục bộ và cảnh báo rõ ràng.
- File `phu_tai.db` và `.streamlit/secrets.toml` **không được đưa lên Git** (đã có `.gitignore`).
