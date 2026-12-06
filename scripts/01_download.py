"""
01_download.py - Download all raw inputs for the Rwanda walking-access-to-health project.

Run once from any Python 3.8+ (standard library only, no extra packages):
    python scripts\\01_download.py

Files are written to data\\raw\\<source>\\. Existing complete files are skipped,
so the script can be re-run safely after an interrupted download.
Total size is roughly 450 MB.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
UA = {"User-Agent": "gis-portfolio-downloader/1.0"}

# Rwanda bounding box (WGS84) with a small buffer, used for WCS clipping
BBOX = {"lon_min": 28.8, "lon_max": 31.0, "lat_min": -2.9, "lat_max": -1.0}

# ---------------------------------------------------------------------------
# Static download list: (subfolder, file name, url)
# ---------------------------------------------------------------------------
FILES = [
    # WorldPop Global2 R2025A, constrained, 100 m, year 2026 (current year)
    ("worldpop", "rwa_pop_2026_CN_100m_R2025A_v1.tif",
     "https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2026/RWA/v1/100m/constrained/"
     "rwa_pop_2026_CN_100m_R2025A_v1.tif"),
    # WHO / KEMRI public health facilities in sub-Saharan Africa (Maina et al. 2019)
    ("who_kemri", "SSA_MFL_130219.xlsx",
     "https://ndownloader.figshare.com/files/14379593"),
    # healthsites.io (OSM-based), via HDX
    ("healthsites", "rwanda_healthsites.geojson",
     "https://data.humdata.org/dataset/67ca8390-678a-4eb0-8c06-a12d86df1033/resource/"
     "64be7983-aaa2-4b9c-ae5c-3b4a7fff66aa/download/rwanda.geojson"),
    # OpenStreetMap extract (roads, water, POIs incl. health amenities)
    ("osm", "rwanda-latest-free.gpkg.zip",
     "https://download.geofabrik.de/africa/rwanda/rwanda-latest-free.gpkg.zip"),
    # ESA WorldCover 2021 v200, 10 m (3x3 degree tiles covering Rwanda)
    ("worldcover", "ESA_WorldCover_10m_2021_v200_S03E027_Map.tif",
     "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
     "ESA_WorldCover_10m_2021_v200_S03E027_Map.tif"),
    ("worldcover", "ESA_WorldCover_10m_2021_v200_S03E030_Map.tif",
     "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
     "ESA_WorldCover_10m_2021_v200_S03E030_Map.tif"),
]

# Copernicus DEM GLO-30 1x1 degree tiles (AWS open data). Tiles that do not
# exist (e.g. no land) return 404 and are skipped.
for lat in ("S01", "S02", "S03"):
    for lon in ("E028", "E029", "E030"):
        tile = f"Copernicus_DSM_COG_10_{lat}_00_{lon}_00_DEM"
        FILES.append(("copdem", f"{tile}.tif",
                      f"https://copernicus-dem-30m.s3.amazonaws.com/{tile}/{tile}.tif"))

# Malaria Atlas Project 2020 walking-only layers, clipped to Rwanda via WCS
MAP_WCS = "https://data.malariaatlas.org/geoserver/Accessibility/wcs"
for cov, name in [
    ("Accessibility__202001_Global_Walking_Only_Travel_Time_To_Healthcare",
     "map_2020_walking_travel_time_healthcare_rwa.tif"),
    ("Accessibility__202001_Global_Walking_Only_Friction_Surface",
     "map_2020_walking_friction_rwa.tif"),
]:
    url = (f"{MAP_WCS}?service=WCS&version=2.0.1&request=GetCoverage&coverageId={cov}"
           f"&subset=Long({BBOX['lon_min']},{BBOX['lon_max']})"
           f"&subset=Lat({BBOX['lat_min']},{BBOX['lat_max']})&format=image/tiff")
    FILES.append(("map", name, url))


def download(url, dest, retries=4):
    """Download url to dest with retries; skip if dest already exists and is non-empty."""
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  skip (exists)  {dest.name}")
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        sys.stdout.write(f"\r  {dest.name}: {done/1e6:6.1f} / {total/1e6:.1f} MB")
                    else:
                        sys.stdout.write(f"\r  {dest.name}: {done/1e6:6.1f} MB")
                    sys.stdout.flush()
            print()
            tmp.replace(dest)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f"  not found (404), skipped: {dest.name}")
                return False
            print(f"\n  HTTP {e.code} on attempt {attempt}: {dest.name}")
        except Exception as e:  # network hiccups
            print(f"\n  error on attempt {attempt}: {e}")
        time.sleep(2 ** attempt)
    print(f"  FAILED: {dest.name}")
    return False


def geoboundaries():
    """Resolve current geoBoundaries gbOpen download URLs (ADM0-ADM2) via the API."""
    out = []
    for level in ("ADM0", "ADM1", "ADM2"):
        api = f"https://www.geoboundaries.org/api/current/gbOpen/RWA/{level}/"
        req = urllib.request.Request(api, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            meta = json.load(r)
        out.append(("geoboundaries", f"geoBoundaries-RWA-{level}.geojson", meta["gjDownloadURL"]))
        (RAW / "geoboundaries").mkdir(parents=True, exist_ok=True)
        (RAW / "geoboundaries" / f"geoBoundaries-RWA-{level}_meta.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8")
    return out


def main():
    jobs = list(FILES)
    try:
        jobs += geoboundaries()
    except Exception as e:
        print(f"geoBoundaries API failed: {e}")

    failed = []
    for sub, name, url in jobs:
        print(f"[{sub}]")
        ok = download(url, RAW / sub / name)
        if not ok and sub != "copdem":
            failed.append(name)

    # Write a machine-readable log of what was downloaded and when
    log = [{"folder": s, "file": n, "url": u,
            "exists": (RAW / s / n).exists()} for s, n, u in jobs]
    (RAW / "download_log.json").write_text(
        json.dumps({"downloaded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "files": log}, indent=2), encoding="utf-8")

    print("\nDone." if not failed else f"\nDone with failures: {failed}")


if __name__ == "__main__":
    main()
