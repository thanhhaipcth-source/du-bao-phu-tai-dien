-- =====================================================================
-- TẠO BẢNG CHO CHƯƠNG TRÌNH DỰ BÁO PHỤ TẢI  (Supabase / PostgreSQL)
-- Vào Supabase -> SQL Editor -> dán toàn bộ file này -> Run
-- =====================================================================

create table if not exists tram (
  ma_tram       text primary key,
  ten_tram      text not null,
  dia_ban       text,
  loai_phu_tai  text,
  ghi_chu       text,
  updated_at    timestamptz default now()
);

create table if not exists so_lieu (
  id            bigserial primary key,
  ma_tram       text not null references tram(ma_tram) on delete cascade,
  nam           int  not null,
  thang         int  not null check (thang between 1 and 12),
  san_luong_kwh numeric,
  p_max_kw      numeric,
  ghi_chu       text,
  nguoi_nhap    text,
  updated_at    timestamptz default now(),
  unique (ma_tram, nam, thang)          -- khóa này chống trùng khi nhiều người nhập
);

create index if not exists idx_so_lieu_tram on so_lieu(ma_tram, nam, thang);

-- (Tùy chọn) bật RLS nếu dùng khóa anon:
-- alter table tram    enable row level security;
-- alter table so_lieu enable row level security;
-- create policy "cho phep doc ghi" on tram    for all using (true) with check (true);
-- create policy "cho phep doc ghi" on so_lieu for all using (true) with check (true);

-- Kiểm tra:
-- select count(*) from tram;
-- select count(*) from so_lieu;

-- =====================================================================
-- BỔ SUNG: bảng biến kinh tế - xã hội (dùng cho mô hình hồi quy đa biến)
-- =====================================================================
create table if not exists bien_ngoai (
  id          bigserial primary key,
  nam         int not null,
  thang       int not null check (thang between 1 and 12),
  gdp         numeric,      -- GDP/GRDP của địa bàn (tỷ đồng)
  so_kh       numeric,      -- tổng số khách hàng đang vận hành
  nhiet_do    numeric,      -- nhiệt độ trung bình tháng (°C)
  cdd         numeric,      -- chỉ số làm mát (độ-ngày)
  ghi_chu     text,
  nguoi_nhap  text,
  updated_at  timestamptz default now(),
  unique (nam, thang)
);

grant all privileges on bien_ngoai to service_role, anon, authenticated;
grant all privileges on all sequences in schema public to service_role, anon, authenticated;

create index if not exists idx_bien_ngoai_ky on bien_ngoai(nam, thang);
