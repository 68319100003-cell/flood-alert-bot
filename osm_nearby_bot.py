#!/usr/bin/env python3
"""บอทตัวที่ 2: ดึงศูนย์พักพิงและจุดเสบียงจริงจาก OpenStreetMap (รอบจุดน้ำท่วม กทม.) -> ส่งเข้า Supabase"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, timezone

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
SOURCE_NAME = "OpenStreetMap (OSM)"
SOURCE_URL = "https://www.openstreetmap.org"
TZ = timezone(timedelta(hours=7))
RADIUS_M = 2000  # ค้นหารัศมี 2 กม. รอบจุดแจ้งเตือนน้ำท่วม

def http(url, method="GET", headers=None, body=None, is_form=False):
    h = {"User-Agent": "FloodAlertBot/1.0 (Bangkok Flood Response)"}
    h.update(headers or {})
    data = None
    if body is not None:
        if is_form:
            data = urllib.parse.urlencode(body).encode("utf-8")
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, method=method, headers=h, data=data)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            t = r.read().decode("utf-8")
            return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]} -> {e.read().decode(errors='replace')[:250]}")

def query_overpass(lat, lng):
    q = f"""
    [out:json][timeout:25];
    (
      node["amenity"~"school|place_of_worship|community_centre|hospital|pharmacy"](around:{RADIUS_M},{lat},{lng});
      way["amenity"~"school|place_of_worship|community_centre|hospital"](around:{RADIUS_M},{lat},{lng});
      node["shop"~"convenience|supermarket"](around:{RADIUS_M},{lat},{lng});
    );
    out center 40;
    """
    last_err = None
    for url in OVERPASS_URLS:
        try:
            return http(url, "POST", body={"data": q}, is_form=True)
        except Exception as e:
            last_err = e
            time.sleep(1)
    raise RuntimeError(f"Overpass ล้มเหลวทุกเซิร์ฟเวอร์: {last_err}")

# แคชรูปภาพเพื่อไม่ให้ยิง API ซ้ำ ๆ ในรอบเดียวกัน
IMG_CACHE = {}

def fetch_wikimedia_image(name):
    """ค้นหารูปถ่ายจริงจาก Wikipedia/Wikimedia ภาษาไทยและอังกฤษ"""
    if name in IMG_CACHE:
        return IMG_CACHE[name]
    clean = name.split("(")[0].strip()
    if len(clean) < 3 or "7-eleven" in clean.lower():
        return None
    for lang in ("th", "en"):
        try:
            u = (f"https://{lang}.wikipedia.org/w/api.php?action=query&format=json"
                 f"&prop=pageimages&piprop=thumbnail&pithumbsize=640&titles={urllib.parse.quote(clean)}")
            res = http(u)
            pages = (res or {}).get("query", {}).get("pages", {})
            for p in pages.values():
                src = p.get("thumbnail", {}).get("source")
                if src:
                    IMG_CACHE[name] = src
                    return src
        except Exception:
            pass
    IMG_CACHE[name] = None
    return None

def get_shelter_img(name, amenity, tags):
    img = fetch_wikimedia_image(name)
    if img:
        return img
    if tags.get("wikimedia_commons"):
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(tags['wikimedia_commons'])}"
    return ""

def get_supply_img(name, is_med):
    if "7-eleven" in name.lower():
        return "https://upload.wikimedia.org/wikipedia/commons/thumb/4/40/7-eleven_logo.svg/512px-7-eleven_logo.svg.png"
    img = fetch_wikimedia_image(name)
    if img:
        return img
    if is_med:
        return "https://upload.wikimedia.org/wikipedia/commons/thumb/1/1a/Red_Cross_icon.svg/512px-Red_Cross_icon.svg.png"
    return ""

def main():
    base = os.environ["SUPABASE_URL"].strip().rstrip("/")
    key = os.environ["SUPABASE_SECRET_KEY"].strip()
    H = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    now = datetime.now(TZ).isoformat()

    # ดึง source_id
    src = http(f"{base}/rest/v1/sources?name=eq.{urllib.parse.quote(SOURCE_NAME)}&select=id", headers=H)
    sid = src[0]["id"] if src else http(
        f"{base}/rest/v1/sources", "POST", {**H, "Prefer": "return=representation"},
        {"name": SOURCE_NAME, "url": SOURCE_URL, "kind": "api"}
    )[0]["id"]

    # ดึงจุดแจ้งเตือนล่าสุดใน กทม. (ไม่เกิน 5 จุด เพื่อไม่ให้ติด Rate Limit)
    alerts = http(
        f"{base}/rest/v1/alerts?status=eq.approved&lat=not.is.null&lng=not.is.null"
        f"&order=observed_at.desc&limit=5&select=area_name,lat,lng",
        headers=H
    ) or []

    if not alerts:
        # ค่าเริ่มต้นใจกลาง กทม. กรณีไม่มีจุดแจ้งเตือนที่ active
        alerts = [{"area_name": "เขตพระนคร", "lat": 13.7563, "lng": 100.5018}]

    shelters, supplies = [], []
    seen_ids = set()

    for a in alerts:
        lat, lng, area = a["lat"], a["lng"], a.get("area_name", "")
        print(f"กำลังค้นหาสถานที่ใน กทม. รอบ: {area} ({lat}, {lng})...")
        try:
            res = query_overpass(lat, lng)
            for el in res.get("elements", []):
                ext_id = f"osm-{el['type']}-{el['id']}"
                if ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)

                tags = el.get("tags", {})
                name = tags.get("name:th") or tags.get("name")
                if not name:
                    continue
                branch = tags.get("branch") or tags.get("addr:street") or tags.get("addr:subdistrict") or area
                if branch and branch not in name:
                    name = f"{name} (สาขา{branch})"

                elat = el.get("lat") or el.get("center", {}).get("lat")
                elng = el.get("lon") or el.get("center", {}).get("lon")
                if elat is None or elng is None:
                    continue

                amenity = tags.get("amenity", "")
                if amenity in ("school", "place_of_worship", "community_centre"):
                    shelters.append({
                        "name": name,
                        "area": area,
                        "province": "กรุงเทพมหานคร",
                        "lat": elat,
                        "lng": elng,
                        "availability": "open",
                        "facilities": [],
                        "status": "approved",
                        "image_url": get_shelter_img(name, amenity, tags),
                        "source_id": sid,
                        "external_id": ext_id,
                    })
                else:
                    is_med = amenity in ("hospital", "pharmacy")
                    supplies.append({
                        "name": name,
                        "kind": "สถานพยาบาล" if is_med else "ร้านค้า",
                        "items": "น้ำดื่ม ยาเวชภัณฑ์" if is_med else "น้ำดื่ม อาหารแห้ง",
                        "area": area,
                        "province": "กรุงเทพมหานคร",
                        "lat": elat,
                        "lng": elng,
                        "status": "approved",
                        "image_url": get_supply_img(name, is_med),
                        "source_id": sid,
                        "external_id": ext_id,
                    })
        except Exception as e:
            print(f"ข้าม {area} เนื่องจาก: {e}", file=sys.stderr)

    # ส่งเข้า Supabase แบบ Merge-Duplicates (อัปเดตทับข้อมูลเดิมอัตโนมัติ)
    upsert_h = {**H, "Prefer": "resolution=merge-duplicates,return=minimal"}
    if shelters:
        http(f"{base}/rest/v1/shelters?on_conflict=source_id,external_id", "POST", upsert_h, shelters)
        print(f"อัปเดตศูนย์พักพิงสำเร็จ {len(shelters)} แห่ง")
    if supplies:
        # ส่งเข้าตาราง supply_points (ตามโครงสร้างจริงใน Supabase)
        http(f"{base}/rest/v1/supply_points?on_conflict=source_id,external_id", "POST", upsert_h, supplies)
        print(f"อัปเดตจุดเสบียงสำเร็จ {len(supplies)} แห่ง")

if __name__ == "__main__":
    main()
