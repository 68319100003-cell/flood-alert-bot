#!/usr/bin/env python3
"""บอทตัวที่ 2: ค้นหาโรงเรียน/วัด (shelters) และร้านค้า/ตลาด (supply_points) รอบจุดเสี่ยงภัย"""
import json, os, time, urllib.request, urllib.parse

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
RADIUS_M = 3000

def http(url, method="GET", headers=None, data=None):
    h = {"User-Agent": "FloodAlertBot/1.0"}
    h.update(headers or {})
    req = urllib.request.Request(url, method=method, headers=h, data=data)
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
        return json.loads(t) if t else None

def query_overpass(lat, lng):
    q = f"""
    [out:json][timeout:25];
    (
      node["amenity"~"school|place_of_worship|community_centre"](around:{RADIUS_M},{lat},{lng});
      way["amenity"~"school|place_of_worship|community_centre"](around:{RADIUS_M},{lat},{lng});
      node["shop"~"supermarket|convenience"](around:{RADIUS_M},{lat},{lng});
      node["amenity"~"marketplace|hospital|pharmacy"](around:{RADIUS_M},{lat},{lng});
    );
    out center 20;
    """
    return http(OVERPASS_URL, "POST", data=urllib.parse.urlencode({"data": q}).encode())

def main():
    base = os.environ["SUPABASE_URL"].strip().rstrip("/")
    key = os.environ["SUPABASE_SECRET_KEY"].strip()
    H = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    alerts = http(f"{base}/rest/v1/alerts?lat=not.is.null&lng=not.is.null&order=created_at.desc&limit=10", headers=H)
    if not alerts:
        print("ไม่พบจุดเสี่ยงภัยที่มีพิกัด")
        return

    shelters, supplies = [], []
    for a in alerts:
        lat, lng, prov, area = a["lat"], a["lng"], a.get("province", ""), a.get("area_name", "")
        print(f"กำลังค้นหาสถานที่รอบ: {area} ({lat}, {lng})...")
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
                        "province": prov,
                        "lat": elat,
                        "lng": elng,
                        "availability": "open",
                        "external_id": ext_id
                    })
                else:
                    item_label = "ยาเวชภัณฑ์ การแพทย์" if amenity in ("hospital", "pharmacy") else "น้ำดื่ม อาหารแห้ง"
                    supplies.append({
                        "name": name,
                        "items": item_label,
                        "area": area,
                        "province": prov,
                        "lat": elat,
                        "lng": elng,
                        "status": "available",
                        "external_id": ext_id
                    })
            time.sleep(2)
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

    print(f"บันทึกสำเร็จ -> ศูนย์พักพิง {len(uniq_shelters)} แห่ง | จุดเสบียง {len(uniq_supplies)} แห่ง")

if __name__ == "__main__":
    main()
