#!/usr/bin/env python3
"""บอทตัวที่ 2: ค้นหาโรงเรียน/วัด (shelters) และร้านค้า/ตลาด (supply_points) รอบจุดเสี่ยงภัยเฉพาะกรุงเทพมหานคร พร้อมรูปภาพอัตโนมัติ"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
]
RADIUS_M = 3000

def get_shelter_img(name, amenity):
    if amenity == "place_of_worship" or "วัด" in name:
        return "https://images.unsplash.com/photo-1528181304800-259b08848526?w=400&q=80"
    if amenity == "school" or "โรงเรียน" in name or "อนุบาล" in name:
        return "https://images.unsplash.com/photo-1580582932707-520aed937b7b?w=400&q=80"
    return "https://images.unsplash.com/photo-1577896851231-70ef18881754?w=400&q=80"

def get_supply_img(name, is_med):
    if is_med or "โรงพยาบาล" in name or "ยา" in name:
        return "https://images.unsplash.com/photo-1519494026892-80bbd2d6fd0d?w=400&q=80"
    if "ตลาด" in name or "marketplace" in name.lower():
        return "https://images.unsplash.com/photo-1533900298318-6b8da08a523e?w=400&q=80"
    return "https://images.unsplash.com/photo-1604719312566-8912e9227c6a?w=400&q=80"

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
                        "image_url": get_shelter_img(name, amenity),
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
                        "image_url": get_supply_img(name, is_med),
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
