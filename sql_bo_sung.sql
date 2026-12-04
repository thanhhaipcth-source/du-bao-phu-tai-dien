create table if not exists bien_ngoai (
  id bigserial primary key,
  nam int not null, thang int not null check (thang between 1 and 12),
  gdp numeric, so_kh numeric, nhiet_do numeric, cdd numeric,
  ghi_chu text, nguoi_nhap text,
  updated_at timestamptz default now(),
  unique (nam, thang)
);
grant all privileges on bien_ngoai to service_role, anon, authenticated;
grant all privileges on all sequences in schema public to service_role, anon, authenticated;
create index if not exists idx_bien_ngoai_ky on bien_ngoai(nam, thang);