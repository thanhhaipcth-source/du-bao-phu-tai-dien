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
