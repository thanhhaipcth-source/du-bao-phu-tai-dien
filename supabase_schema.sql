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

-- =====================================================================
-- BỔ SUNG (bản nâng cấp): thời tiết, loại phụ tải, lịch sử huấn luyện
-- =====================================================================
create table if not exists thoi_tiet (
  id bigserial primary key,
  nam int not null, thang int not null check (thang between 1 and 12),
  db_t_max numeric, db_t_min numeric, db_t_tb numeric, db_gio_nang numeric,
  db_luong_mua numeric, db_gio_mua numeric,
  tt_t_max numeric, tt_t_min numeric, tt_t_tb numeric, tt_gio_nang numeric,
  tt_luong_mua numeric, tt_gio_mua numeric,
  nguon text, ghi_chu text, nguoi_nhap text,
  updated_at timestamptz default now(),
  unique (nam, thang)
);

create table if not exists loai_phu_tai (
  ma_loai    text primary key,
  ten_loai   text not null,
  he_so_nhiet numeric default 0.5,
  he_so_mua   numeric default 0.3,
  thu_tu      int default 99,
  ghi_chu     text,
  updated_at  timestamptz default now()
);

create table if not exists lich_su_mo_hinh (
  id bigserial primary key,
  ngay text, n_ky int, bien text, r2 numeric, mape numeric, beta text, ghi_chu text
);

insert into loai_phu_tai(ma_loai,ten_loai,he_so_nhiet,he_so_mua,thu_tu,ghi_chu) values
 ('SH','Sinh hoạt',1.00,0.00,1,''), ('HC','Cơ quan hành chính',0.85,0.00,2,''),
 ('DM','Dệt may, giầy da',0.60,0.30,3,''), ('GK','Sản xuất gỗ, cây keo',0.20,0.85,4,''),
 ('DA','Sản xuất đá',0.20,0.90,5,''), ('CT','Công trình xây dựng',0.20,0.60,6,''),
 ('NN','Nông nghiệp, tưới tiêu',0.70,-0.20,7,''), ('KD','Kinh doanh, dịch vụ',0.90,0.10,8,''),
 ('Khac','Ngành nghề khác',0.50,0.30,9,'')
on conflict (ma_loai) do nothing;

grant all privileges on thoi_tiet, loai_phu_tai, lich_su_mo_hinh to service_role, anon, authenticated;
grant all privileges on all sequences in schema public to service_role, anon, authenticated;

create index if not exists idx_thoi_tiet_ky on thoi_tiet(nam, thang);

-- =====================================================================
-- BỔ SUNG v3: MỨC SỐNG — điều chỉnh hệ số nhạy nhiệt độ cho TBA sinh hoạt
-- =====================================================================
create table if not exists muc_song (
  ma_ms      text primary key,
  ten_ms     text not null,
  he_so_nhiet numeric default 1.0,
  thu_tu      int default 99,
  ghi_chu     text,
  updated_at  timestamptz default now()
);

-- bổ sung cột mức sống cho bảng trạm (an toàn, chỉ thêm nếu chưa có)
alter table tram add column if not exists muc_song text;

insert into muc_song(ma_ms,ten_ms,he_so_nhiet,thu_tu,ghi_chu) values
 ('Cao','Cao (đô thị, thị trấn)',1.30,1,'Nhiều điều hòa, nhạy nhất với nắng nóng'),
 ('Kha','Khá (nông thôn gần đường, chợ)',1.15,2,''),
 ('TB','Trung bình',1.00,3,'Mức chuẩn để so sánh'),
 ('Thap','Thấp (vùng sâu, xa)',0.80,4,'Chủ yếu quạt, ít nhạy nhiệt'),
 ('RatThap','Rất thấp (đặc biệt khó khăn)',0.60,5,'Ít thiết bị làm mát')
on conflict (ma_ms) do nothing;

grant all privileges on muc_song to service_role, anon, authenticated;
grant all privileges on all sequences in schema public to service_role, anon, authenticated;
