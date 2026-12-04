"""
TẦNG LƯU TRỮ 2 CHẾ ĐỘ  (dùng chung cho app dự báo phụ tải)
==========================================================
- Chế độ ONLINE (nhiều người dùng): Supabase (PostgreSQL) qua REST API.
  Bật bằng cách khai báo trong .streamlit/secrets.toml:
        SUPABASE_URL = "https://xxxx.supabase.co"
        SUPABASE_KEY = "sb_secret_..."   (hoặc service_role / anon key)
- Chế độ OFFLINE (1 máy, chạy thử): SQLite file phu_tai.db (không cần khai báo gì).

Đặc điểm an toàn cho nhiều người dùng đồng thời:
  * Khóa chính/khóa duy nhất (ma_tram, nam, thang) + UPSERT
    => hai người nhập cùng một kỳ thì GHI ĐÈ, không sinh dòng trùng.
  * Mọi hàm trả về (ok, thông_báo) — app luôn hiển thị được kết quả thật.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime

import pandas as pd

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phu_tai.db")

COT_TRAM = ["ma_tram", "ten_tram", "dia_ban", "loai_phu_tai", "ghi_chu"]
COT_SO_LIEU = ["ma_tram", "nam", "thang", "san_luong_kwh", "p_max_kw", "ghi_chu", "nguoi_nhap"]
COT_BIEN_NGOAI = ["nam", "thang", "gdp", "so_kh", "nhiet_do", "cdd", "ghi_chu", "nguoi_nhap"]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ══════════════════════════════════════════════════════ SQLite (offline)
class SQLiteBackend:
    ten = "SQLite (file cục bộ)"

    def __init__(self, path: str = None):
        self.path = path or DB_PATH
        self.init()

    def _con(self):
        c = sqlite3.connect(self.path)
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def init(self):
        con = self._con()
        with con:
            con.execute("""CREATE TABLE IF NOT EXISTS tram(
                ma_tram TEXT PRIMARY KEY, ten_tram TEXT NOT NULL, dia_ban TEXT,
                loai_phu_tai TEXT, ghi_chu TEXT, updated_at TEXT)""")
            con.execute("""CREATE TABLE IF NOT EXISTS so_lieu(
                id INTEGER PRIMARY KEY AUTOINCREMENT, ma_tram TEXT NOT NULL,
                nam INTEGER NOT NULL, thang INTEGER NOT NULL,
                san_luong_kwh REAL, p_max_kw REAL, ghi_chu TEXT, nguoi_nhap TEXT,
                updated_at TEXT, UNIQUE(ma_tram, nam, thang),
                FOREIGN KEY (ma_tram) REFERENCES tram(ma_tram) ON DELETE CASCADE)""")
            con.execute("""CREATE TABLE IF NOT EXISTS bien_ngoai(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nam INTEGER NOT NULL, thang INTEGER NOT NULL,
                gdp REAL, so_kh REAL, nhiet_do REAL, cdd REAL,
                ghi_chu TEXT, nguoi_nhap TEXT, updated_at TEXT,
                UNIQUE(nam, thang))""")
        con.close()

    def doc_tram(self) -> pd.DataFrame:
        con = self._con()
        try:
            df = pd.read_sql_query("SELECT * FROM tram ORDER BY ma_tram", con)
        except Exception:
            df = pd.DataFrame(columns=COT_TRAM)
        finally:
            con.close()
        return df

    def them_tram(self, ma, ten, dia_ban="", loai="", ghi_chu=""):
        ma, ten = (ma or "").strip(), (ten or "").strip()
        if not ma:
            return False, "Chưa nhập Mã trạm."
        if not ten:
            return False, "Chưa nhập Tên trạm."
        con = self._con()
        try:
            with con:
                con.execute("""INSERT INTO tram(ma_tram,ten_tram,dia_ban,loai_phu_tai,ghi_chu,updated_at)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(ma_tram) DO UPDATE SET
                    ten_tram=excluded.ten_tram, dia_ban=excluded.dia_ban,
                    loai_phu_tai=excluded.loai_phu_tai, ghi_chu=excluded.ghi_chu,
                    updated_at=excluded.updated_at""",
                            (ma, ten, dia_ban, loai, ghi_chu, _now()))
            return True, f"Đã lưu trạm '{ma} - {ten}'."
        except Exception as e:
            return False, f"LỖI khi lưu trạm: {e}"
        finally:
            con.close()

    def xoa_tram(self, ma):
        con = self._con()
        try:
            with con:
                con.execute("DELETE FROM tram WHERE ma_tram=?", (ma,))
            return True, f"Đã xóa trạm '{ma}' và toàn bộ số liệu của trạm."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"
        finally:
            con.close()

    # ---------------------------------------------- biến kinh tế - xã hội
    def doc_bien_ngoai(self) -> pd.DataFrame:
        con = self._con()
        try:
            df = pd.read_sql_query("SELECT * FROM bien_ngoai ORDER BY nam, thang", con)
        except Exception:
            df = pd.DataFrame(columns=COT_BIEN_NGOAI)
        finally:
            con.close()
        return df

    def luu_bien_ngoai(self, records):
        ok_n, loi = 0, []
        con = self._con()
        try:
            with con:
                for r in records:
                    try:
                        con.execute("""INSERT INTO bien_ngoai(nam,thang,gdp,so_kh,nhiet_do,cdd,
                            ghi_chu,nguoi_nhap,updated_at) VALUES(?,?,?,?,?,?,?,?,?)
                            ON CONFLICT(nam,thang) DO UPDATE SET
                              gdp=excluded.gdp, so_kh=excluded.so_kh, nhiet_do=excluded.nhiet_do,
                              cdd=excluded.cdd, ghi_chu=excluded.ghi_chu,
                              nguoi_nhap=excluded.nguoi_nhap, updated_at=excluded.updated_at""",
                                    (int(r["nam"]), int(r["thang"]), r.get("gdp"), r.get("so_kh"),
                                     r.get("nhiet_do"), r.get("cdd"), r.get("ghi_chu", ""),
                                     r.get("nguoi_nhap", ""), _now()))
                        ok_n += 1
                    except Exception as e:
                        loi.append(f"{r.get('thang')}/{r.get('nam')}: {e}")
        finally:
            con.close()
        return _thong_bao(ok_n, loi, len(records))

    def xoa_bien_ngoai(self, nam, thang):
        con = self._con()
        try:
            with con:
                con.execute("DELETE FROM bien_ngoai WHERE nam=? AND thang=?", (int(nam), int(thang)))
            return True, f"Đã xóa biến KT-XH kỳ {thang}/{nam}."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"
        finally:
            con.close()

    def doc_so_lieu(self) -> pd.DataFrame:
        con = self._con()
        try:
            df = pd.read_sql_query("""SELECT s.*, t.ten_tram, t.dia_ban FROM so_lieu s
                LEFT JOIN tram t ON t.ma_tram=s.ma_tram
                ORDER BY s.ma_tram, s.nam, s.thang""", con)
        except Exception:
            df = pd.DataFrame(columns=COT_SO_LIEU)
        finally:
            con.close()
        return df

    def luu_so_lieu(self, records):
        ok_n, loi = 0, []
        con = self._con()
        try:
            with con:
                for r in records:
                    try:
                        con.execute("""INSERT INTO so_lieu(ma_tram,nam,thang,san_luong_kwh,
                            p_max_kw,ghi_chu,nguoi_nhap,updated_at) VALUES(?,?,?,?,?,?,?,?)
                            ON CONFLICT(ma_tram,nam,thang) DO UPDATE SET
                            san_luong_kwh=excluded.san_luong_kwh, p_max_kw=excluded.p_max_kw,
                            ghi_chu=excluded.ghi_chu, nguoi_nhap=excluded.nguoi_nhap,
                            updated_at=excluded.updated_at""",
                                    (r["ma_tram"], int(r["nam"]), int(r["thang"]),
                                     r.get("san_luong_kwh"), r.get("p_max_kw"),
                                     r.get("ghi_chu", ""), r.get("nguoi_nhap", ""), _now()))
                        ok_n += 1
                    except Exception as e:
                        loi.append(f"{r.get('ma_tram')} {r.get('thang')}/{r.get('nam')}: {e}")
        finally:
            con.close()
        return _thong_bao(ok_n, loi, len(records))

    def xoa_so_lieu(self, ids):
        con = self._con()
        try:
            with con:
                con.executemany("DELETE FROM so_lieu WHERE id=?", [(i,) for i in ids])
            return True, f"Đã xóa {len(ids)} dòng số liệu."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"
        finally:
            con.close()


# ══════════════════════════════════════════════════════ Supabase (online)
class SupabaseBackend:
    ten = "Supabase (đám mây, nhiều người dùng)"

    def __init__(self, url: str, key: str, timeout: int = 30):
        self.url = url.rstrip("/") + "/rest/v1"
        self.h = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        self.timeout = timeout

    def _req(self, method, table, params=None, json=None, prefer=None):
        import requests
        h = dict(self.h)
        if prefer:
            h["Prefer"] = prefer
        r = requests.request(method, f"{self.url}/{table}", headers=h,
                             params=params, json=json, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase HTTP {r.status_code}: {r.text[:300]}")
        if not r.text:
            return []
        try:
            return r.json()
        except Exception:
            return []

    def init(self):
        """Kiểm tra kết nối + bảng tồn tại."""
        self._req("GET", "tram", params={"select": "ma_tram", "limit": 1})

    def doc_tram(self) -> pd.DataFrame:
        try:
            rows = self._req("GET", "tram", params={"select": "*", "order": "ma_tram"})
            return pd.DataFrame(rows) if rows else pd.DataFrame(columns=COT_TRAM)
        except Exception:
            return pd.DataFrame(columns=COT_TRAM)

    def them_tram(self, ma, ten, dia_ban="", loai="", ghi_chu=""):
        ma, ten = (ma or "").strip(), (ten or "").strip()
        if not ma:
            return False, "Chưa nhập Mã trạm."
        if not ten:
            return False, "Chưa nhập Tên trạm."
        try:
            self._req("POST", "tram", json=[{
                "ma_tram": ma, "ten_tram": ten, "dia_ban": dia_ban,
                "loai_phu_tai": loai, "ghi_chu": ghi_chu, "updated_at": _now()}],
                prefer="resolution=merge-duplicates,return=minimal")
            return True, f"Đã lưu trạm '{ma} - {ten}' lên máy chủ."
        except Exception as e:
            return False, f"LỖI khi lưu trạm: {e}"

    def xoa_tram(self, ma):
        try:
            self._req("DELETE", "tram", params={"ma_tram": f"eq.{ma}"})
            return True, f"Đã xóa trạm '{ma}' và số liệu liên quan."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"

    # ---------------------------------------------- biến kinh tế - xã hội
    def doc_bien_ngoai(self) -> pd.DataFrame:
        try:
            rows = self._req("GET", "bien_ngoai", params={"select": "*", "order": "nam,thang"})
            return pd.DataFrame(rows) if rows else pd.DataFrame(columns=COT_BIEN_NGOAI)
        except Exception:
            return pd.DataFrame(columns=COT_BIEN_NGOAI)

    def luu_bien_ngoai(self, records):
        if not records:
            return False, "Không có dòng nào để lưu.", 0
        payload = [{"nam": int(r["nam"]), "thang": int(r["thang"]),
                    "gdp": r.get("gdp"), "so_kh": r.get("so_kh"),
                    "nhiet_do": r.get("nhiet_do"), "cdd": r.get("cdd"),
                    "ghi_chu": r.get("ghi_chu", ""), "nguoi_nhap": r.get("nguoi_nhap", ""),
                    "updated_at": _now()} for r in records]
        try:
            self._req("POST", "bien_ngoai", json=payload,
                      params={"on_conflict": "nam,thang"},
                      prefer="resolution=merge-duplicates,return=minimal")
            return True, f"Đã lưu {len(payload)} kỳ biến KT-XH lên máy chủ.", len(payload)
        except Exception as e:
            return False, f"LỖI khi lưu biến KT-XH: {e}", 0

    def xoa_bien_ngoai(self, nam, thang):
        try:
            self._req("DELETE", "bien_ngoai", params={"nam": f"eq.{int(nam)}", "thang": f"eq.{int(thang)}"})
            return True, f"Đã xóa biến KT-XH kỳ {thang}/{nam}."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"

    def doc_so_lieu(self) -> pd.DataFrame:
        try:
            rows = self._req("GET", "so_lieu", params={
                "select": "*,tram(ten_tram,dia_ban)",
                "order": "ma_tram,nam,thang"})
            if not rows:
                return pd.DataFrame(columns=COT_SO_LIEU)
            df = pd.DataFrame(rows)
            if "tram" in df.columns:
                df["ten_tram"] = df["tram"].apply(lambda x: (x or {}).get("ten_tram") if isinstance(x, dict) else None)
                df["dia_ban"] = df["tram"].apply(lambda x: (x or {}).get("dia_ban") if isinstance(x, dict) else None)
                df = df.drop(columns=["tram"])
            return df
        except Exception:
            return pd.DataFrame(columns=COT_SO_LIEU)

    def luu_so_lieu(self, records):
        if not records:
            return False, "Không có dòng nào để lưu.", 0
        payload = []
        for r in records:
            payload.append({
                "ma_tram": r["ma_tram"], "nam": int(r["nam"]), "thang": int(r["thang"]),
                "san_luong_kwh": r.get("san_luong_kwh"), "p_max_kw": r.get("p_max_kw"),
                "ghi_chu": r.get("ghi_chu", ""), "nguoi_nhap": r.get("nguoi_nhap", ""),
                "updated_at": _now()})
        try:
            # on_conflict BẮT BUỘC: PostgREST cần biết cột khóa để ghi đè đúng dòng
            self._req("POST", "so_lieu", json=payload,
                      params={"on_conflict": "ma_tram,nam,thang"},
                      prefer="resolution=merge-duplicates,return=minimal")
            return True, f"Đã lưu {len(payload)} dòng lên máy chủ.", len(payload)
        except Exception as e:
            return False, f"LỖI khi lưu số liệu: {e}", 0

    def xoa_so_lieu(self, ids):
        try:
            self._req("DELETE", "so_lieu", params={"id": "in.(" + ",".join(str(i) for i in ids) + ")"})
            return True, f"Đã xóa {len(ids)} dòng số liệu."
        except Exception as e:
            return False, f"LỖI khi xóa: {e}"


def _thong_bao(ok_n, loi, tong):
    if ok_n and not loi:
        return True, f"Đã lưu {ok_n}/{tong} dòng số liệu.", ok_n
    if ok_n and loi:
        return True, f"Đã lưu {ok_n}/{tong} dòng, {len(loi)} dòng lỗi: " + "; ".join(loi[:3]), ok_n
    return False, "Không lưu được dòng nào. " + "; ".join(loi[:3]), 0


# ══════════════════════════════════════════════════════ Factory
def lay_backend(secrets=None):
    """Ưu tiên Supabase nếu có cấu hình; nếu không thì dùng SQLite cục bộ.

    Trả về (backend, ghi_chú). Không bao giờ raise — app vẫn chạy được.
    """
    url = key = None
    if secrets is not None:
        try:
            url = secrets.get("SUPABASE_URL")
            key = secrets.get("SUPABASE_KEY")
        except Exception:
            url = key = None
    url = url or os.environ.get("SUPABASE_URL")
    key = key or os.environ.get("SUPABASE_KEY")

    if url and key:
        try:
            b = SupabaseBackend(url, key)
            b.init()
            return b, "Đang chạy ONLINE — dữ liệu lưu trên Supabase, nhiều người dùng chung."
        except Exception as e:
            fb = SQLiteBackend()
            return fb, (f"⚠️ Không kết nối được Supabase ({e}). "
                        f"Đã tự chuyển sang lưu cục bộ — dữ liệu sẽ KHÔNG chia sẻ giữa các máy.")
    return SQLiteBackend(), ("Đang chạy OFFLINE (SQLite cục bộ). "
                             "Khai báo SUPABASE_URL/SUPABASE_KEY trong secrets để dùng chung online.")
