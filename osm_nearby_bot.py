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

IMG_CACHE = {}

def fetch_wikimedia_image(name):
    """ค้นหารูปถ่ายจริงจาก Wikipedia/Wikimedia ภาษาไทยและอังกฤษ"""
    clean = name.split("(")[0].strip()
    if len(clean) < 3:
        return None
    if clean in IMG_CACHE:
        return IMG_CACHE[clean]
    for lang in ("th", "en"):
        try:
            u = (f"https://{lang}.wikipedia.org/w/api.php?action=query&format=json"
                 f"&prop=pageimages&piprop=thumbnail&pithumbsize=640&titles={urllib.parse.quote(clean)}")
            res = http(u)
            pages = (res or {}).get("query", {}).get("pages", {})
            for p in pages.values():
                src = p.get("thumbnail", {}).get("source")
                if src:
                    IMG_CACHE[clean] = src
                    return src
        except Exception:
            pass
    IMG_CACHE[clean] = None
    return None

# โลโก้/ภาพตัวแทนสำหรับแบรนด์และประเภทสถานที่ (โหลดไว ไม่โดนบล็อก)
BRAND_IMAGES = {
    "7-eleven": "https://www.google.com/s2/favicons?domain=7eleven.co.th&sz=256",
    "7 eleven": "https://www.google.com/s2/favicons?domain=7eleven.co.th&sz=256",
    "familymart": "https://www.google.com/s2/favicons?domain=familymart.co.th&sz=256",
    "family mart": "https://www.google.com/s2/favicons?domain=familymart.co.th&sz=256",
    "lotus": "https://www.google.com/s2/favicons?domain=lotuss.com&sz=256",
    "tops": "https://www.google.com/s2/favicons?domain=tops.co.th&sz=256",
    "ท็อปส์": "https://www.google.com/s2/favicons?domain=tops.co.th&sz=256",
    "เซ็นทรัล ฟูดฮอลล์": "https://www.google.com/s2/favicons?domain=centralfoodhall.com&sz=256",
    "central food hall": "https://www.google.com/s2/favicons?domain=centralfoodhall.com&sz=256",
    "big c": "https://www.google.com/s2/favicons?domain=bigc.co.th&sz=256",
    "mini big c": "https://www.google.com/s2/favicons?domain=bigc.co.th&sz=256",
    "makro": "https://www.google.com/s2/favicons?domain=makro.pro&sz=256",
    "foodland": "https://www.google.com/s2/favicons?domain=foodland.co.th&sz=256",
    "villa market": "https://www.google.com/s2/favicons?domain=villamarket.com&sz=256",
    "lemon farm": "https://www.google.com/s2/favicons?domain=lemonfarm.com&sz=256",
    "cj": "https://www.google.com/s2/favicons?domain=cjexpress.co.th&sz=256",
    "lawson": "https://www.google.com/s2/favicons?domain=lawson108.com&sz=256",
    "ลอว์สัน": "https://www.google.com/s2/favicons?domain=lawson108.com&sz=256",
    "ufm": "https://www.google.com/s2/favicons?domain=ufmfujisuper.com&sz=256",
    "fuji super": "https://www.google.com/s2/favicons?domain=ufmfujisuper.com&sz=256",
}

SCHOOL_IMGS = [
    "https://images.unsplash.com/photo-1580582932707-520aed937b7b?w=600&q=80",
    "https://images.unsplash.com/photo-1562774053-701939374585?w=600&q=80",
    "https://images.unsplash.com/photo-1523050854058-8df90110c9f1?w=600&q=80",
    "https://images.unsplash.com/photo-1509062522246-3755977927d7?w=600&q=80",
]

TEMPLE_IMGS = [
    "https://images.unsplash.com/photo-1563492065599-3520f775eeed?w=600&q=80",
    "https://images.unsplash.com/photo-1528181304800-259b08848526?w=600&q=80",
    "https://images.unsplash.com/photo-1508009603885-50cf7c579365?w=600&q=80",
    "https://images.unsplash.com/photo-1519451241324-20b4ea2c4220?w=600&q=80",
]

SHELTER_IMGS = [
    "https://images.unsplash.com/photo-1497366216548-37526070297c?w=600&q=80",
    "https://images.unsplash.com/photo-1497366811353-6870744d04b2?w=600&q=80",
    "https://images.unsplash.com/photo-1519167758481-83f550bb49b3?w=600&q=80",
]

MED_IMGS = [
    "https://images.unsplash.com/photo-1584308666744-24d5c474f2ae?w=600&q=80",
    "https://images.unsplash.com/photo-1576091160550-2173dba999ef?w=600&q=80",
    "https://images.unsplash.com/photo-1587854692152-cbe660dbde88?w=600&q=80",
]

SUPPLY_IMGS = [
    "https://images.unsplash.com/photo-1604719312566-8912e9227c6a?w=600&q=80",
    "https://images.unsplash.com/photo-1542838132-92c53300491e?w=600&q=80",
    "https://images.unsplash.com/photo-1578916171728-46686eac8d58?w=600&q=80",
    "https://images.unsplash.com/photo-1588964895597-cfccd6e2dbf9?w=600&q=80",
]

def _pick_img(pool, key):
    return pool[sum(ord(c) for c in (key or "")) % len(pool)]

def get_shelter_img(name, amenity, tags):
    img = fetch_wikimedia_image(name)
    if img:
        return img
    if tags.get("wikimedia_commons"):
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(tags['wikimedia_commons'])}"
    if amenity == "school":
        return _pick_img(SCHOOL_IMGS, name)
    if amenity == "place_of_worship":
        return _pick_img(TEMPLE_IMGS, name)
    return _pick_img(SHELTER_IMGS, name)

def get_supply_img(name, is_med):
    nl = name.lower()
    for kw, url in BRAND_IMAGES.items():
        if kw in nl:
            return url
    img = fetch_wikimedia_image(name)
    if img:
        return img
    if is_med:
        return _pick_img(MED_IMGS, name)
    return _pick_img(SUPPLY_IMGS, name)
def format_place_name(base_name, tags, area, el_id):
    """จัดรูปแบบชื่อสถานที่และสาขาให้เป็นธรรมชาติและไม่ซ้ำกัน"""
    branch = tags.get("branch")
    street = tags.get("addr:street")
    subdist = tags.get("addr:subdistrict")
    short_id = str(el_id)[-3:]  # เลขท้าย 3 หลักสำหรับแยกสาขาที่ชื่อเหมือนกัน

    if branch and branch not in base_name:
        return f"{base_name} (สาขา{branch})"
    if street and street not in base_name:
        return f"{base_name} ({street})"
    if subdist and subdist not in base_name:
        return f"{base_name} ({subdist})"
    if area and area not in base_name:
        return f"{base_name} ({area} #{short_id})"
    return base_name

def main():
    base = os.environ["SUPABASE_URL"].strip().rstrip("/")
    key = os.environ["SUPABASE_SECRET_KEY"].strip()
    H = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    src = http(f"{base}/rest/v1/sources?name=eq.{urllib.parse.quote(SOURCE_NAME)}&select=id", headers=H)
    sid = src[0]["id"] if src else http(
        f"{base}/rest/v1/sources", "POST", {**H, "Prefer": "return=representation"},
        {"name": SOURCE_NAME, "url": SOURCE_URL, "kind": "api"}
    )[0]["id"]

    alerts = http(
        f"{base}/rest/v1/alerts?status=eq.approved&lat=not.is.null&lng=not.is.null"
        f"&order=observed_at.desc&limit=5&select=area_name,lat,lng",
        headers=H
    ) or []

    if not alerts:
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
                raw_name = tags.get("name:th") or tags.get("name")
                if not raw_name:
                    continue

                name = format_place_name(raw_name, tags, area, el["id"])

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
                        "image_url": get_shelter_img(raw_name, amenity, tags),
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
                        "image_url": get_supply_img(raw_name, is_med),
                        "source_id": sid,
                        "external_id": ext_id,
                    })
        except Exception as e:
            print(f"ข้าม {area} เนื่องจาก: {e}", file=sys.stderr)

    upsert_h = {**H, "Prefer": "resolution=merge-duplicates,return=minimal"}
    if shelters:
        http(f"{base}/rest/v1/shelters?on_conflict=external_id", "POST", upsert_h, shelters)
        print(f"อัปเดตศูนย์พักพิงสำเร็จ {len(shelters)} แห่ง")
    if supplies:
        http(f"{base}/rest/v1/supply_points?on_conflict=external_id", "POST", upsert_h, supplies)
        print(f"อัปเดตจุดเสบียงสำเร็จ {len(supplies)} แห่ง")

if __name__ == "__main__":
    main()
