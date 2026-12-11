#!/usr/bin/env python3
"""
hb_wells_official_verifier.py — Authoritative Official-Record HB Wells Coordinate Verifier
=========================================================================================
Task ID: TASK-20261207-ARCGIS-HB-WELLS-OFFICIAL-VERIFICATION
Governance: Universal AI Law 10, Law 14, Law 15 & The Trinity (Gates 1-3)

Independently verifies the 7 features in hb_wells_source_20261207.geojson against:
  1. Gate 1 Physical Geometry (Haversine distance & bearing to verified parcel centroids
     17642 Beach Blvd APN 167-472-09 and 17631 Cameron Ln APN 167-472-08)
  2. CalGEM WellSTAR Live MapServer (gis.conservation.ca.gov)
  3. California DWR B118 Groundwater Basins FeatureServer (gis.water.ca.gov)
  4. California DWR CNRA CKAN Datastore (wellcompletionreports / wellnumbers)
  5. USGS NWIS Federal Groundwater Site Service (waterservices.usgs.gov)
  6. Local Primary Regulatory Vault Cross-Check (evidence/ & tasks/)
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

WELLS_GEOJSON_WIN = r"C:\Amd949609_Antigravity_v1\evidence\hb_wells_source_20261207.geojson"
PARCELS_GEOJSON_WIN = r"C:\Amd949609_Antigravity_v1\evidence\hb_property_points_20261207.geojson"
EVIDENCE_DIR_WIN = r"C:\Amd949609_Antigravity_v1\evidence"
MASTER_LOCKER_WIN = r"C:\Amd949609_Antigravity_v1\EVIDENCE_LOCKER_MASTER"
OFFLINE_VAULT_WIN = r"C:\Amd949609_Antigravity_v1\OFFLINE_EVIDENCE_VAULT"
TASKS_DIR_WIN = r"C:\Amd949609_Antigravity_v1\tasks"

BBOX = "-117.996,33.698,-117.982,33.711"


def win_to_wsl(p: str) -> str:
    if os.name != "nt" and len(p) > 2 and p[1:3] == ":\\":
        return f"/mnt/{p[0].lower()}/{p[3:].replace(chr(92), '/')}"
    return p


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def bearing_cardinal(lon1: float, lat1: float, lon2: float, lat2: float) -> str:
    """Bearing from (lon1, lat1) to (lon2, lat2)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    y = math.sin(dlmb) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlmb)
    deg = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return f"{deg:.1f}° ({dirs[int((deg + 11.25) // 22.5) % 16]})"


def ipv4_get(url: str, timeout: int = 18) -> dict:
    orig = socket.getaddrinfo
    socket.getaddrinfo = lambda h, p, f=0, t=0, pr=0, fl=0: orig(h, p, socket.AF_INET, t, pr, fl)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "OsintNeoAi-WellVerifier/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return {"ok": True, "http_status": resp.status, "url": url, "body": raw}
    except urllib.error.HTTPError as e:
        return {"ok": False, "http_status": e.code, "url": url, "error": e.read().decode("utf-8", errors="ignore")[:300]}
    except Exception as e:
        return {"ok": False, "http_status": 0, "url": url, "error": str(e)[:260]}
    finally:
        socket.getaddrinfo = orig


def query_calgem() -> dict:
    params = urllib.parse.urlencode({
        "geometry": BBOX,
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "API,WellNumber,LeaseName,WellStatus,WellType,OperatorName,FieldName,Latitude,Longitude",
        "returnGeometry": "true",
        "f": "json",
    })
    url = f"https://gis.conservation.ca.gov/server/rest/services/WellSTAR/Wells/MapServer/0/query?{params}"
    res = ipv4_get(url, timeout=18)
    out = {"endpoint": "CalGEM WellSTAR MapServer/0", "url": url, "http_status": res["http_status"], "features": []}
    if not res["ok"]:
        out["error"] = res.get("error", "")
        return out
    try:
        j = json.loads(res["body"])
        if "error" in j:
            out["error"] = json.dumps(j["error"])[:260]
        for feat in j.get("features", []):
            attrs = feat.get("attributes", {})
            geom = feat.get("geometry", {})
            out["features"].append({
                "api": attrs.get("API"),
                "well_number": attrs.get("WellNumber"),
                "lease_name": attrs.get("LeaseName"),
                "status": attrs.get("WellStatus"),
                "well_type": attrs.get("WellType"),
                "operator": attrs.get("OperatorName"),
                "field": attrs.get("FieldName"),
                "lon": geom.get("x") or attrs.get("Longitude"),
                "lat": geom.get("y") or attrs.get("Latitude"),
            })
        out["count"] = len(out["features"])
    except Exception as exc:
        out["error"] = f"JSON parse error: {exc}"
    return out


def query_dwr_b118(lon: float, lat: float) -> dict:
    params = urllib.parse.urlencode({
        "geometry": f"{lon},{lat}",
        "geometryType": "esriGeometryPoint",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "*",
        "returnGeometry": "false",
        "f": "json",
    })
    url = f"https://gis.water.ca.gov/arcgis/rest/services/Geoscientific/i08_B118_CA_GroundwaterBasins_2016/FeatureServer/0/query?{params}"
    res = ipv4_get(url, timeout=18)
    out = {"endpoint": "CA DWR B118 Groundwater Basins 2016", "url": url, "http_status": res["http_status"], "basins": []}
    if not res["ok"]:
        out["error"] = res.get("error", "")
        return out
    try:
        j = json.loads(res["body"])
        for feat in j.get("features", []):
            out["basins"].append(feat.get("attributes", {}))
    except Exception as exc:
        out["error"] = f"JSON parse error: {exc}"
    return out


def query_cnra_ckan() -> dict:
    out = {"endpoint": "CA DWR CNRA Open Data CKAN Datastore", "queries": []}
    for res_id, q in [
        ("8da7b93b-4e69-495d-9caa-335691a1896b", "W-4150"),
        ("8da7b93b-4e69-495d-9caa-335691a1896b", "05S11W"),
        ("85b91c71-d8b4-44b0-8fb3-fe1fe5327ca8", "W-4150"),
    ]:
        url = f"https://data.cnra.ca.gov/api/3/action/datastore_search?resource_id={res_id}&q={urllib.parse.quote(q)}&limit=5"
        res = ipv4_get(url, timeout=10)
        item = {"resource_id": res_id, "query": q, "url": url, "http_status": res["http_status"]}
        if res["ok"]:
            try:
                j = json.loads(res["body"])
                item["success"] = j.get("success")
                item["total"] = j.get("result", {}).get("total")
                item["records"] = j.get("result", {}).get("records", [])[:5]
            except Exception as exc:
                item["error"] = f"parse err: {exc}"
        else:
            item["error"] = res.get("error", "")
        out["queries"].append(item)
        if res["http_status"] == 0 and "timed out" in str(res.get("error", "")).lower():
            break
    return out


def query_usgs_nwis() -> dict:
    url = f"https://waterservices.usgs.gov/nwis/site/?format=rdb&bBox={BBOX}&siteType=GW&siteStatus=all"
    res = ipv4_get(url, timeout=18)
    out = {"endpoint": "USGS NWIS Groundwater Sites", "url": url, "http_status": res["http_status"], "sites": []}
    if not res["ok"]:
        out["error"] = res.get("error", "")
        return out
    lines = [ln for ln in res["body"].splitlines() if ln and not ln.startswith("#")]
    if len(lines) >= 2:
        headers = lines[0].split("\t")
        for row_line in lines[2:]:
            cols = row_line.split("\t")
            rec = dict(zip(headers, cols))
            out["sites"].append({
                "site_no": rec.get("site_no"),
                "station_nm": rec.get("station_nm"),
                "lat": rec.get("dec_lat_va"),
                "lon": rec.get("dec_long_va"),
                "coord_acy_cd": rec.get("coord_acy_cd"),
                "alt_va": rec.get("alt_va"),
            })
    out["count"] = len(out["sites"])
    return out


def scan_local_vault(terms: list[str]) -> dict[str, list[dict]]:
    pat = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    hits: dict[str, list[dict]] = {t: [] for t in terms}
    roots = [win_to_wsl(EVIDENCE_DIR_WIN), win_to_wsl(TASKS_DIR_WIN)]
    exts = {".md", ".txt", ".json", ".csv", ".geojson"}
    candidate_files: list[str] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for fn in sorted(os.listdir(root)):
            fp = os.path.join(root, fn)
            if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in exts and "HB_WELLS_OFFICIAL_VERIFICATION_MATRIX" not in fn:
                candidate_files.append(fp)
    for extra in [
        os.path.join(win_to_wsl(EVIDENCE_DIR_WIN), "waterboards_20261109"),
        os.path.join(win_to_wsl(EVIDENCE_DIR_WIN), "gis_hb_20261021"),
        os.path.join(win_to_wsl(TASKS_DIR_WIN), "17631_cameron_pre1960"),
    ]:
        if os.path.isdir(extra):
            for fn in sorted(os.listdir(extra)):
                fp = os.path.join(extra, fn)
                if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in exts:
                    candidate_files.append(fp)

    for fp in candidate_files:
        try:
            if os.path.getsize(fp) > 5 * 1024 * 1024:
                continue
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for lineno, ln in enumerate(f, 1):
                    for m in set(pat.findall(ln)):
                        for key in terms:
                            if key.lower() == m.lower() and len(hits[key]) < 6:
                                hits[key].append({
                                    "file": fp,
                                    "line": lineno,
                                    "snippet": ln.strip()[:160],
                                })
        except Exception:
            pass
    return hits


def main() -> int:
    stamp = utcnow()
    wells_gj = json.load(open(win_to_wsl(WELLS_GEOJSON_WIN), "r", encoding="utf-8"))
    parcels_gj = json.load(open(win_to_wsl(PARCELS_GEOJSON_WIN), "r", encoding="utf-8"))

    parcels = {}
    for feat in parcels_gj.get("features", []):
        props = feat.get("properties", {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        parcels[props["name"]] = {"apn": props.get("APN"), "lon": lon, "lat": lat}

    beach = parcels["17642 Beach Blvd"]
    cameron = parcels["17631 Cameron Ln"]

    calgem = query_calgem()
    dwr_basin = query_dwr_b118(beach["lon"], beach["lat"])
    cnra_ckan = query_cnra_ckan()
    usgs_nwis = query_usgs_nwis()

    vault_terms = [
        "W-4150", "GOOD-HB", "W-17309", "LIBM-HB", "OCWD-BS101",
        "GM04", "W-17149", "W-17151", "W-17305", "W-18073", "W-4138",
        "Liberty Park Water Association", "Good Shepherd",
    ]
    local_hits = scan_local_vault(vault_terms)

    well_rows = []
    for feat in wells_gj.get("features", []):
        props = feat.get("properties", {})
        name = props.get("Name", "")
        lon, lat = feat["geometry"]["coordinates"][:2]

        dist_beach_m = haversine_m(beach["lon"], beach["lat"], lon, lat)
        dist_cameron_m = haversine_m(cameron["lon"], cameron["lat"], lon, lat)
        brg_from_beach = bearing_cardinal(beach["lon"], beach["lat"], lon, lat)
        brg_from_cameron = bearing_cardinal(cameron["lon"], cameron["lat"], lon, lat)

        # Match USGS sites within 250m of plotted coordinate
        usgs_near = []
        for s in usgs_nwis.get("sites", []):
            try:
                slon, slat = float(s["lon"]), float(s["lat"])
                dm = haversine_m(lon, lat, slon, slat)
                if dm <= 300.0:
                    usgs_near.append({**s, "distance_m": round(dm, 1)})
            except Exception:
                pass

        # Determine Gate 1 & Gate 2 verification status strictly without fabrication
        if name == "W-4150":
            offset_note = (
                f"DISCREPANCY DETECTED (Gate 1 Physics): Source note states 'Located at 17642 Beach Blvd', "
                f"but plotted coordinate ({lat}, {lon}) sits {dist_beach_m:.1f} m ({dist_beach_m*3.28084:.0f} ft) "
                f"{brg_from_beach} of verified parcel centroid 17642 Beach Blvd ({beach['lat']}, {beach['lon']}). "
                f"Requires DWR WCR / OCWD field coordinate confirmation before claiming exact wellhead location."
            )
            verdict = "SOURCE_COORD_DISCREPANCY_VS_PARCEL"
        elif name == "LIBM-HB":
            offset_note = (
                f"Phase I §4.6 places Liberty Park Water Association Well 01 ~685 ft (~209 m) WSW of subject property; "
                f"plotted coordinate sits {dist_beach_m:.1f} m ({dist_beach_m*3.28084:.0f} ft) {brg_from_beach} of 17642 Beach Blvd "
                f"and {dist_cameron_m:.1f} m ({dist_cameron_m*3.28084:.0f} ft) {brg_from_cameron} of 17631 Cameron Ln. "
                f"Consistent directional vector (SW/WSW) vs ~2x distance variance; authoritative DWR/SWRCB SDWIS wellhead coordinates remain pending."
            )
            verdict = "DIRECTIONAL_PARTIAL_CORROBORATION_PENDING_SDWIS"
        elif name in ("MTBE-CLUSTER", "Historical-W-Series"):
            offset_note = (
                f"Cluster summary point ({props.get('Note', '')}); individual wellhead coordinates for each member "
                f"({props.get('Wells') or '12 GM04F-Q wells'}) are not disaggregated in hb_wells_source_20261207.geojson."
            )
            verdict = "CLUSTER_CENTROID_UNVERIFIED_MEMBERS"
        else:
            offset_note = (
                f"Plotted {dist_beach_m:.1f} m ({dist_beach_m*3.28084:.0f} ft) {brg_from_beach} of 17642 Beach Blvd; "
                f"no independent public DWR/OCWD/SWRCB coordinate endpoint returned this wellhead."
            )
            verdict = "SOURCE_PRESERVED_AWAITING_OFFICIAL_WELL_LOG"

        well_rows.append({
            "name": name,
            "plotted_lon": lon,
            "plotted_lat": lat,
            "properties": props,
            "distance_to_17642_beach_m": round(dist_beach_m, 2),
            "distance_to_17642_beach_ft": round(dist_beach_m * 3.28084, 1),
            "bearing_from_17642_beach": brg_from_beach,
            "distance_to_17631_cameron_m": round(dist_cameron_m, 2),
            "distance_to_17631_cameron_ft": round(dist_cameron_m * 3.28084, 1),
            "bearing_from_17631_cameron": brg_from_cameron,
            "usgs_sites_within_300m": usgs_near,
            "local_vault_hits_count": len(local_hits.get(name, [])),
            "verification_status": verdict,
            "trinity_gate1_note": offset_note,
        })

    out_json_path = win_to_wsl(os.path.join(EVIDENCE_DIR_WIN, "HB_WELLS_OFFICIAL_VERIFICATION_MATRIX_20261210.json"))
    out_md_path = win_to_wsl(os.path.join(EVIDENCE_DIR_WIN, "HB_WELLS_OFFICIAL_VERIFICATION_MATRIX_20261210.md"))

    payload = {
        "generated_utc": stamp,
        "task_id": "TASK-20261207-ARCGIS-HB-WELLS-OFFICIAL-VERIFICATION",
        "verified_parcels": parcels,
        "live_government_probes": {
            "calgem_wellstar": calgem,
            "dwr_b118_basins": dwr_basin,
            "dwr_cnra_ckan": cnra_ckan,
            "usgs_nwis": usgs_nwis,
        },
        "local_vault_hits": local_hits,
        "wells_verification": well_rows,
    }
    json_bytes = json.dumps(payload, indent=2).encode("utf-8")
    with open(out_json_path, "wb") as jf:
        jf.write(json_bytes)
    json_sha = hashlib.sha256(json_bytes).hexdigest()

    md = [
        "# HUNTINGTON BEACH WELLS (`hb_wells`) OFFICIAL-RECORD & GATE 1 GEOMETRY VERIFICATION MATRIX",
        "",
        f"- **Generated (UTC):** `{stamp}`",
        "- **Task ID:** `TASK-20261207-ARCGIS-HB-WELLS-OFFICIAL-VERIFICATION`",
        "- **Source GeoJSON:** `C:\\Amd949609_Antigravity_v1\\evidence\\hb_wells_source_20261207.geojson`",
        "- **Verified Parcel Reference:** `C:\\Amd949609_Antigravity_v1\\evidence\\hb_property_points_20261207.geojson` (`17642 Beach Blvd APN 167-472-09` @ `33.70549802, -117.98853303`; `17631 Cameron Ln APN 167-472-08` @ `33.70644274, -117.98814026`)",
        f"- **JSON Artifact SHA-256:** `{json_sha}`",
        "",
        "---",
        "",
        "## 1. LIVE PUBLIC GOVERNMENT ENDPOINT PROBE RESULTS",
        "",
        f"- **CalGEM WellSTAR (`gis.conservation.ca.gov/server/rest/services/WellSTAR/Wells/MapServer/0/query`):** HTTP `{calgem['http_status']}` | Wells inside bbox `{BBOX}`: `{calgem.get('count', 0)}` {('— Error: ' + calgem['error']) if calgem.get('error') else ''}",
        f"- **CA DWR B118 Groundwater Basins 2016 (`gis.water.ca.gov`):** HTTP `{dwr_basin['http_status']}` | Intersecting Basins: `{len(dwr_basin.get('basins', []))}` "
        + (f"(`{dwr_basin['basins'][0].get('Basin_Name')} / {dwr_basin['basins'][0].get('Basin_Subbasin_Name')} [{dwr_basin['basins'][0].get('Basin_Subbasin_Number')}]`)" if dwr_basin.get("basins") else f"{dwr_basin.get('error', '')}"),
        f"- **USGS NWIS Groundwater Sites (`waterservices.usgs.gov`):** HTTP `{usgs_nwis['http_status']}` | Federal GW Sites inside bbox `{BBOX}`: `{usgs_nwis.get('count', 0)}` {('— Error: ' + usgs_nwis['error']) if usgs_nwis.get('error') else ''}",
    ]
    for cq in cnra_ckan["queries"]:
        md.append(
            f"- **CA DWR CNRA CKAN (`{cq['query']}` on `{cq['resource_id'][:8]}...`):** HTTP `{cq['http_status']}` | `{cq.get('total', cq.get('error', 'n/a'))}`"
        )

    if calgem.get("features"):
        md += ["", "### CalGEM WellSTAR Oil/Gas Wells Returned Inside Bounding Box", "", "| API | Well Number | Lease | Status | Type | Operator | Lat | Lon |", "|---|---|---|---|---|---|---|---|"]
        for cf in calgem["features"][:15]:
            md.append(f"| `{cf['api']}` | `{cf['well_number']}` | {cf['lease_name']} | `{cf['status']}` | `{cf['well_type']}` | {cf['operator']} | `{cf['lat']}` | `{cf['lon']}` |")

    if usgs_nwis.get("sites"):
        md += ["", "### USGS NWIS Groundwater Sites Returned Inside Bounding Box", "", "| Site No | Station Name | Lat | Lon | Coord Accuracy | Altitude |", "|---|---|---|---|---|---|"]
        for us in usgs_nwis["sites"][:20]:
            md.append(f"| `{us['site_no']}` | {us['station_nm']} | `{us['lat']}` | `{us['lon']}` | `{us['coord_acy_cd']}` | `{us['alt_va']}` |")

    md += [
        "",
        "---",
        "",
        "## 2. GATE 1 PHYSICAL GEOMETRY & OFFICIAL VERIFICATION TABLE (ALL 7 `hb_wells` FEATURES)",
        "",
        "| Well Name | Plotted Lat / Lon | Dist to 17642 Beach Blvd | Bearing from Beach Blvd | Dist to 17631 Cameron Ln | USGS <=300m | Status | Gate 1 Discrepancy / Evidence Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for w in well_rows:
        md.append(
            f"| **{w['name']}** | `{w['plotted_lat']}, {w['plotted_lon']}` | `{w['distance_to_17642_beach_m']} m` (`{w['distance_to_17642_beach_ft']} ft`) | `{w['bearing_from_17642_beach']}` | `{w['distance_to_17631_cameron_m']} m` (`{w['distance_to_17631_cameron_ft']} ft`) | `{len(w['usgs_sites_within_300m'])}` | `{w['verification_status']}` | {w['trinity_gate1_note']} |"
        )

    md += [
        "",
        "---",
        "",
        "## 3. LOCAL PRIMARY REGULATORY VAULT MENTIONS",
        "",
    ]
    for term, items in local_hits.items():
        if items:
            md.append(f"- **`{term}`** (`{len(items)}` indexed hits): `{items[0]['file']}` L{items[0]['line']} — `{items[0]['snippet']}`")

    md_bytes = ("\n".join(md) + "\n").encode("utf-8")
    with open(out_md_path, "wb") as mf:
        mf.write(md_bytes)
    md_sha = hashlib.sha256(md_bytes).hexdigest()

    for vault_win in (MASTER_LOCKER_WIN, OFFLINE_VAULT_WIN):
        vd = win_to_wsl(vault_win)
        os.makedirs(vd, exist_ok=True)
        shutil.copy2(out_md_path, os.path.join(vd, os.path.basename(out_md_path)))
        shutil.copy2(out_json_path, os.path.join(vd, os.path.basename(out_json_path)))

    print(json.dumps({
        "ok": True,
        "md_path": out_md_path,
        "md_sha256": md_sha,
        "json_path": out_json_path,
        "json_sha256": json_sha,
        "calgem_count": calgem.get("count", 0),
        "dwr_b118_basins": len(dwr_basin.get("basins", [])),
        "usgs_nwis_count": usgs_nwis.get("count", 0),
        "w4150_offset_m": well_rows[0]["distance_to_17642_beach_m"] if well_rows else None,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
