"""
08_web_map.py - Phase 7: standalone web map (MapLibre GL JS + OpenFreeMap basemap).

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\08_web_map.py

All data (travel-time overlays as PNG, districts and facilities as GeoJSON) are embedded
in output/web/index.html, so the file works on its own (internet only for basemap and library).
"""

import base64
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
from osgeo import gdal, osr

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
PROC, OUT = ROOT / "data" / "processed", ROOT / "output"
WEB = OUT / "web"
WEB.mkdir(parents=True, exist_ok=True)
GPKG = PROC / "rwanda_healthcare.gpkg"

CLASSES = [(0, 30, (253, 231, 37)), (30, 60, (94, 201, 98)), (60, 120, (33, 145, 140)), (120, 1e9, (59, 82, 139))]


def overlay(name):
    """Warp travel time to Web Mercator, classify to RGBA PNG, return data URI + lon/lat corners."""
    tmp = WEB / f"_{name}_3857.tif"
    gdal.Warp(str(tmp), str(PROC / f"tt_{name}_min_100m.tif"), dstSRS="EPSG:3857", xRes=100, yRes=100,
              resampleAlg="near", dstNodata=-9999)
    ds = gdal.Open(str(tmp))
    a = ds.GetRasterBand(1).ReadAsArray()
    gt, nx, ny = ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize
    rgba = np.zeros((ny, nx, 4), "uint8")
    for lo, hi, c in CLASSES:
        m = (a >= lo) & (a < hi)
        rgba[m, :3] = c
        rgba[m, 3] = 255
    mem = gdal.GetDriverByName("MEM").Create("", nx, ny, 4, gdal.GDT_Byte)
    for i in range(4):
        mem.GetRasterBand(i + 1).WriteArray(rgba[:, :, i])
    png = WEB / f"_{name}.png"
    gdal.GetDriverByName("PNG").CreateCopy(str(png), mem, options=["ZLEVEL=9"])
    src, dst = osr.SpatialReference(), osr.SpatialReference()
    src.ImportFromEPSG(3857)
    dst.ImportFromEPSG(4326)
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    tr = osr.CoordinateTransformation(src, dst)
    x0, y0, x1, y1 = gt[0], gt[3], gt[0] + nx * gt[1], gt[3] + ny * gt[5]
    corners = [tr.TransformPoint(x, y)[:2] for x, y in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
    uri = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    ds = None
    tmp.unlink()
    png.unlink()
    return uri, [[round(c[0], 6), round(c[1], 6)] for c in corners]


tt_primary, corners = overlay("primary")
tt_hospital, corners_h = overlay("hospital")

d = gpd.read_file(GPKG, layer="adm2_access").to_crs(4326)
d["geometry"] = d.geometry.simplify(0.0008, preserve_topology=True)
keep = ["name", "province", "population", "primary_mean_tt_min", "primary_pct_gt30", "primary_pct_gt60",
        "primary_pct_gt120", "hospital_mean_tt_min", "hospital_pct_gt60", "hospital_pct_gt120", "rank_primary_gt60"]
districts = json.loads(d[keep + ["geometry"]].to_json(drop_id=True))
for f in districts["features"]:
    f["geometry"] = json.loads(json.dumps(f["geometry"]), parse_float=lambda x: round(float(x), 5))

f = gpd.read_file(GPKG, layer="health_facilities").to_crs(4326)
f = f[f.facility_type.isin(["health centre", "hospital", "health post"])]
f["lon"], f["lat"] = f.geometry.x.round(5), f.geometry.y.round(5)
facilities = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [r.lon, r.lat]},
     "properties": {"name": r["name"] or "(unnamed)", "type": r.facility_type, "source": r.source,
                    "district": r.district or ""}} for _, r in f.iterrows()]}

import pandas as pd  # noqa: E402
n =pd.read_csv(OUT / "access_national.csv").set_index("scenario")
stats = {"pct_gt60": float(n.loc["primary", "pct_gt60"]), "pop_gt60": float(n.loc["primary", "pop_60_120"] + n.loc["primary", "pop_gt120"]),
         "pct_gt60_hosp": float(n.loc["hospital", "pct_gt60"])}

html = (Path(__file__).parent / "web_template.html").read_text(encoding="utf-8")
for k, v in {"__TT_PRIMARY__": tt_primary, "__TT_HOSPITAL__": tt_hospital,
             "__CORNERS__": json.dumps(corners), "__CORNERS_H__": json.dumps(corners_h),
             "__DISTRICTS__": json.dumps(districts, separators=(",", ":")),
             "__FACILITIES__": json.dumps(facilities, separators=(",", ":")),
             "__STATS__": json.dumps(stats)}.items():
    html = html.replace(k, v)
(WEB / "index.html").write_text(html, encoding="utf-8")
print("web map:", WEB / "index.html", round((WEB / "index.html").stat().st_size / 1e6, 1), "MB")
