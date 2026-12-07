#!/usr/bin/env python3
"""บอทตัวที่ 1: ดึงระดับน้ำจาก ThaiWater (สสน.) -> ส่งเข้าคิว "รออนุมัติ" (alerts.status = 'pending')

ความปลอดภัย: บอทเขียนได้เฉพาะ status='pending' เท่านั้น ต้องมีคนกดอนุมัติในหน้าแอดมินก่อนขึ้นเว็บ
ใช้เฉพาะไลบรารีมาตรฐานของ Python (ไม่ต้อง pip install)

ตัวแปรสภาพแวดล้อม (เก็บเป็น Secret ห้ามใส่ในไฟล์):
  SUPABASE_URL          เช่น https://xxxx.supabase.co
  SUPABASE_SECRET_KEY   คีย์ secret (sb_secret_...)  ห้ามเปิดเผย

ใช้งาน:
  python thaiwater_waterlevel.py --file sample_waterlevel.json --dry-run   # ทดสอบกับไฟล์ ไม่ส่งอะไร
  python thaiwater_waterlevel.py --dry-run                                  # ดึงจริง แต่ไม่เขียนฐานข้อมูล
  python thaiwater_waterlevel.py                                            # ดึงจริงและส่งเข้าคิว
"""
import argparse, json, os, sys, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

API = "https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_load"
SOURCE_NAME = "ThaiWater (สสน.)"
SOURCE_URL = "https://www.thaiwater.net"
WATCH_M = 0.5          # ต่ำกว่าตลิ่งไม่เกินกี่เมตร จึงนับเป็น "เฝ้าระวัง"  (ค่าเริ่มต้น ปรับได้)
MAX_AGE_H = 12         # ข้ามค่าที่เก่ากว่ากี่ชั่วโมง
MAX_ITEMS = 60         # จำนวนสูงสุดต่อรอบ กันคิวล้น
TZ = timezone(timedelta(hours=7))

def http(url, method="GET", headers=None, body=None):
    h = {"User-Agent": "FloodAlertBot/1.0", "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, method=method, headers=h,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read().decode()
            return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {method} {url.split('?')[0]} -> {e.read().decode(errors='replace')[:300]}")

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def dct(x):
    return x if isinstance(x, dict) else {}

def th(d):  # ดึงชื่อภาษาไทยจาก {"th":..,"en":..} (รองรับกรณีเป็นข้อความเฉย ๆ)
    if isinstance(d, str): return d
    d = dct(d)
    return d.get("th") or d.get("en") or ""

def classify(rec):
    """คืน (level, เหตุผล) หรือ None ถ้าไม่ต้องส่งเข้าคิว"""
    sit, diff = rec.get("situation_level"), num(rec.get("diff_wl_bank"))
    text = rec.get("diff_wl_bank_text") or ""
    above, below = "สูงกว่า" in text, "ต่ำกว่า" in text
    if above or sit == 5:
        return "high", "น้ำสูงกว่าตลิ่ง/ล้นตลิ่ง"
    if below and diff is not None and diff <= WATCH_M:
        return "watch", f"ต่ำกว่าตลิ่งเพียง {diff:.2f} ม."
    return None

def build(rec, now):
    st, geo = dct(rec.get("station")), dct(rec.get("geocode"))
    try:
        obs = datetime.strptime(rec["waterlevel_datetime"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except (KeyError, ValueError):
        return None
    if now - obs > timedelta(hours=MAX_AGE_H): return None
    c = classify(rec)
    if not c: return None
    level, why = c
    prov, amp = th(geo.get("province_name")), th(geo.get("amphoe_name"))
    area = ("เขต" if "กรุงเทพ" in prov else "อ.") + amp if amp else ""
    name, river = th(st.get("tele_station_name")), th(rec.get("river_name"))
    if st.get("id") is None or not (area or name): return None   # ไม่มีรหัสสถานี/ชื่อ -> ข้าม
    wl = num(rec.get("waterlevel_msl"))
    detail = (f"สถานี{name}" + (f" ({river})" if river else "") +
              (f" ระดับน้ำ {wl:.2f} ม.รทก." if wl is not None else "") + f" · {why}" +
              f" · ข้อมูลเมื่อ {obs:%d/%m %H:%M} น. · สสน.")
    return {"area_name": area or name, "province": prov, "level": level, "detail": detail,
            "lat": num(st.get("tele_station_lat")), "lng": num(st.get("tele_station_long")),
            "source_url": SOURCE_URL, "observed_at": obs.isoformat(), "status": "pending",
            "external_id": f"wl-{st.get('id')}-{level}-{obs:%Y%m%d}",
            "_rank": 0 if level == "high" else 1}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    now = datetime.now(TZ); err = None; rows = []
    try:
        data = json.load(open(a.file, encoding="utf-8")) if a.file else http(API)
        if not isinstance(data, dict):
            raise ValueError("รูปแบบข้อมูลไม่ตรงที่คาดไว้: " + str(data)[:200])
        recs = dct(data.get("waterlevel_data")).get("data")
        if not isinstance(recs, list):
            raise ValueError("ไม่พบรายการสถานี: " + str(data)[:200])
        rows, bad = [], 0
        for x in recs:
            try:
                r = build(dct(x), now)
            except Exception as e:
                bad += 1
                if bad == 1: print("ข้ามสถานีที่รูปแบบแปลก:", type(e).__name__, e, str(x)[:150])
                continue
            if r: rows.append(r)
        if bad: print(f"ข้าม {bad} สถานีที่รูปแบบแปลก")
        rows.sort(key=lambda r: r["_rank"]); rows = rows[:MAX_ITEMS]
        for r in rows: r.pop("_rank")
        print(f"อ่านได้ {len(recs)} สถานี -> เข้าคิว {len(rows)} รายการ")
    except Exception as e:
        err = f"{type(e).__name__}: {e}"; print("ผิดพลาด:", err, file=sys.stderr)
    if a.dry_run:
        for r in rows: print(json.dumps(r, ensure_ascii=False))
        sys.exit(1 if err else 0)
    base, key = os.environ["SUPABASE_URL"].strip().rstrip("/"), os.environ["SUPABASE_SECRET_KEY"].strip()
    H = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    run = None
    try:
        run = http(f"{base}/rest/v1/bot_runs", "POST", {**H, "Prefer": "return=representation"},
                   {"bot_name": "thaiwater_waterlevel"})[0]["id"]
        if not err and rows:
            src = http(f"{base}/rest/v1/sources?name=eq.{urllib.request.quote(SOURCE_NAME)}&select=id", headers=H)
            sid = src[0]["id"] if src else http(f"{base}/rest/v1/sources", "POST", {**H, "Prefer": "return=representation"},
                    {"name": SOURCE_NAME, "url": SOURCE_URL, "kind": "api"})[0]["id"]
            for r in rows: r["source_id"] = sid
            http(f"{base}/rest/v1/alerts?on_conflict=source_id,external_id", "POST",
                 {**H, "Prefer": "resolution=ignore-duplicates,return=minimal"}, rows)
    except Exception as e:
        e2 = f"{type(e).__name__}: {e}"; err = err or e2
        print("ผิดพลาด (ฐานข้อมูล):", e2, file=sys.stderr)
    if run:
        try: http(f"{base}/rest/v1/bot_runs?id=eq.{run}", "PATCH", {**H, "Prefer": "return=minimal"},
                  {"ok": err is None, "items_found": len(rows), "error": err, "finished_at": now.isoformat()})
        except Exception: pass
    sys.exit(1 if err else 0)

if __name__ == "__main__":
    main()
