#!/usr/bin/env python3
"""บอทตัวที่ 2: ค้นหาโรงเรียน/วัด (shelters) และร้านค้า/ตลาด (supply_points) รอบจุดเสี่ยงภัยเฉพาะกรุงเทพมหานคร พร้อมรูปภาพอัตโนมัติ"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
]
RADIUS_M = 3000

_IMG_CACHE = {}

def fetch_real_image(tags, name):
    """ดึงรูปถ่ายจริงจาก Wikimedia Commons / Wikipedia (ถ้าไม่มีจะคืนค่าว่างเพื่อแสดงไอคอนแทน)"""
    if name in _IMG_CACHE:
        return _IMG_CACHE[name]

    img = ""
    # 1) ถ้าใน OSM มีแท็ก wikidata ให้ดึงรูปหลักจาก Wikidata/Wikipedia
    wd = tags.get("wikidata")
    if wd:
        try:
            url = f"https://www.wikidata.org/wiki/Special:EntityData/{urllib.parse.quote(wd)}.json"
            data = http(url)
            claims = data.get("entities", {}).get(wd, {}).get("claims", {})
            if "P18" in claims:  # P18 = image property บน Wikidata
                filename = claims["P18"][0]["mainsnak"]["datavalue"]["value"]
                img = f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(filename)}?width=400"
        except Exception:
            pass

    # 2) ถ้ายังไม่มีรูป ลองค้นหาจาก Wikipedia ภาษาไทย (เหมาะกับวัด/โรงเรียน/โรงพยาบาลที่มีชื่อเสียง)
    if not img and len(name) >= 4:
        try:
            q = urllib.parse.quote(name)
            url = f"https://th.wikipedia.org/w/api.php?action=query&titles={q}&prop=pageimages&format=json&pithumbsize=400&redirects=1"
            data = http(url)
            pages = data.get("query", {}).get("pages", {})
            for p in pages.values():
                if "thumbnail" in p and "source" in p["thumbnail"]:
                    img = p["thumbnail"]["source"]
                    break
        except Exception:
            pass

    _IMG_CACHE[name] = img
    return img

def get_shelter_img(name, amenity, tags=None):
    return fetch_real_image(tags or {}, name)

def get_supply_img(name, is_med, tags=None):
    return fetch_real_image(tags or {}, name)
def http(url, method="GET", headers=None, data=None):
    h = {"User-Agent": "FloodAlertBot/1.0"}
    h.update(headers or {})
    req = urllib.request.Request(url, method=method, headers=h, data=data)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            t = r.read().decode()
            return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode(errors="replace")
        print(f"HTTP Error {e.code} ที่ {url}: {err_msg[:200]}", file=sys.stderr)
        raise

def query_overpass(lat, lng):
    q = f"""
    [out:json][timeout:20];
    (
      node["amenity"~"school|place_of_worship|community_centre"](around:{RADIUS_M},{lat},{lng});
      way["amenity"~"school|place_of_worship|community_centre"](around:{RADIUS_M},{lat},{lng});
      node["shop"~"supermarket|convenience"](around:{RADIUS_M},{lat},{lng});
      node["amenity"~"marketplace|hospital|pharmacy"](around:{RADIUS_M},{lat},{lng});
    );
    out center 15;
    """
    payload = urllib.parse.urlencode({"data": q}).encode()
    for ep in OVERPASS_ENDPOINTS:
        try:
            return http(ep, "POST", data=payload)
        except Exception as e:
            print(f"เซิร์ฟเวอร์ {ep} คิวเต็ม กำลังสลับตัวสำรอง...", file=sys.stderr)
            time.sleep(2)
    raise RuntimeError("เซิร์ฟเวอร์ Overpass ทุกตัวไม่ว่างชั่วคราว")

def main():
    base = os.environ["SUPABASE_URL"].strip().rstrip("/")
    key = os.environ["SUPABASE_SECRET_KEY"].strip()
    H = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    src = http(f"{base}/rest/v1/sources?name=eq.OpenStreetMap&select=id", headers=H)
    sid = src[0]["id"] if src else http(f"{base}/rest/v1/sources", "POST", {**H, "Prefer": "return=representation"},
            json.dumps({"name": "OpenStreetMap", "url": "https://www.openstreetmap.org", "kind": "api"}).encode())[0]["id"]

    bkk_encoded = urllib.parse.quote("กรุงเทพมหานคร")
    alerts = http(f"{base}/rest/v1/alerts?province=eq.{bkk_encoded}&lat=not.is.null&lng=not.is.null&order=created_at.desc&limit=8", headers=H)
    if not alerts:
        print("ไม่พบจุดเสี่ยงภัยในกรุงเทพมหานครที่มีพิกัด")
        return

    shelters, supplies = [], []
    for a in alerts:
        lat, lng, area = a["lat"], a["lng"], a.get("area_name", "")
        print(f"กำลังค้นหาสถานที่ใน กทม. รอบ: {area} ({lat}, {lng})...")
        try:
            res = query_overpass(lat, lng)
            for el in res.get("elements", []):
                tags = el.get("tags", {})
               name = tags.get("name:th") or tags.get("name")
            if not name: continue
            branch = tags.get("branch") or tags.get("addr:street") or tags.get("addr:subdistrict") or area
            if branch and branch not in name:
                name = f"{name} (สาขา{branch})"
                elat = el.get("lat") or el.get("center", {}).get("lat")
                elng = el.get("lon") or el.get("center", {}).get("lon")
                ext_id = f"osm-{el['type']}-{el['id']}"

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
                        "external_id": ext_id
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
                        "availability": "ok",
                        "status": "approved",
                       "image_url": get_supply_img(name, is_med, tags),

                        "source_id": sid,
                        "external_id": ext_id
                    })
            time.sleep(1)
        except Exception as e:
            print("ข้ามจุดนี้เนื่องจาก:", e)

    uniq_shelters = list({x["external_id"]: x for x in shelters}.values())
    uniq_supplies = list({x["external_id"]: x for x in supplies}.values())

    if uniq_shelters:
        http(f"{base}/rest/v1/shelters?on_conflict=external_id", "POST",
             {**H, "Prefer": "resolution=ignore-duplicates,return=minimal"}, json.dumps(uniq_shelters).encode())
    if uniq_supplies:
        http(f"{base}/rest/v1/supply_points?on_conflict=external_id", "POST",
             {**H, "Prefer": "resolution=ignore-duplicates,return=minimal"}, json.dumps(uniq_supplies).encode())

    print(f"บันทึกสำเร็จ (เฉพาะ กทม.) -> ศูนย์พักพิง {len(uniq_shelters)} แห่ง | จุดเสบียง {len(uniq_supplies)} แห่ง")

if __name__ == "__main__":
    main()
