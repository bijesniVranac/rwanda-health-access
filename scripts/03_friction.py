"""
03_friction.py - Phase 2: walking friction surface (EPSG:32735, 100 m grid).

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\03_friction.py

Model
  base speed (km/h) = road speed where an OSM road/path crosses the cell, otherwise
                      a land-cover speed from ESA WorldCover
  slope factor      = isotropic Tobler hiking function on the mean directional gradient
                      (2/pi x steepest slope; capped at 12 % on roads/paths), computed on a 25 m DEM and
                      aggregated to 100 m as the mean pace (harmonic mean of speed),
                      so steep micro-relief inside a 100 m cell is not smoothed away
  barriers          = open water (WorldCover water + OSM lakes/reservoirs/riverbanks)
                      and the major rivers, except where a road or path crosses (bridge/ford)
  speed             = base speed * slope factor
  friction          = minutes needed to cross one 100 m cell = 6 / speed

Outputs (data/processed, COG):
  walk_speed_kmh_100m.tif, friction_min_per_cell_100m.tif, slope_factor_100m.tif
"""

import json
from pathlib import Path

import numpy as np
from osgeo import gdal

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
RAW, PROC, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed", ROOT / "output"
GPKG = str(PROC / "rwanda_healthcare.gpkg")
COG = ["COMPRESS=DEFLATE", "PREDICTOR=YES", "NUM_THREADS=ALL_CPUS"]

ref = gdal.Open(str(PROC / "worldcover_100m.tif"))
GT, NX, NY, WKT = ref.GetGeoTransform(), ref.RasterXSize, ref.RasterYSize, ref.GetProjection()
TE = (GT[0], GT[3] + NY * GT[5], GT[0] + NX * GT[1], GT[3])

# --- Parameters (km/h, walking) -------------------------------------------
ROAD_SPEED = {  # on-road walking speed; motor traffic is ignored (walking-only model)
    5.0: ["trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link",
          "tertiary", "tertiary_link", "unclassified", "residential", "living_street",
          "service", "pedestrian", "unknown"],
    4.5: ["track", "track_grade1", "track_grade2", "track_grade3", "track_grade4", "track_grade5"],
    4.0: ["path", "footway", "bridleway", "cycleway", "steps"],
}
LANDCOVER_SPEED = {  # ESA WorldCover class -> off-road walking speed
    10: 2.0,   # tree cover
    20: 3.0,   # shrubland
    30: 3.5,   # grassland
    40: 3.0,   # cropland (terraces, fields)
    50: 5.0,   # built-up
    60: 3.5,   # bare / sparse vegetation
    70: 1.0,   # snow and ice (not present)
    80: 0.0,   # permanent water -> barrier
    90: 1.5,   # herbaceous wetland
    95: 1.0,   # mangroves (not present)
    100: 2.5,  # moss and lichen
}
BARRIER_RIVERS = ["Akagera", "Nyabarongo", "Akanyaru", "Ruzizi", "Mukungwa"]
TOBLER_FLAT = 6 * np.exp(-3.5 * 0.05)  # 5.04 km/h on flat ground


def rasterize(sql, burn=1, all_touched=False, res=100, dtype=gdal.GDT_Byte):
    nx, ny = int((TE[2] - TE[0]) / res), int((TE[3] - TE[1]) / res)
    ds = gdal.GetDriverByName("MEM").Create("", nx, ny, 1, dtype)
    ds.SetGeoTransform((TE[0], res, 0, TE[3], 0, -res))
    ds.SetProjection(WKT)
    src = gdal.OpenEx(GPKG)
    lyr = src.ExecuteSQL(sql)
    gdal.RasterizeLayer(ds, [1], lyr, burn_values=[burn],
                        options=["ALL_TOUCHED=TRUE"] if all_touched else [])
    src.ReleaseResultSet(lyr)
    return ds.GetRasterBand(1).ReadAsArray()


def save(arr, name, nodata=-9999.0):
    ds = gdal.GetDriverByName("MEM").Create("", NX, NY, 1, gdal.GDT_Float32)
    ds.SetGeoTransform(GT)
    ds.SetProjection(WKT)
    b = ds.GetRasterBand(1)
    b.SetNoDataValue(nodata)
    b.WriteArray(np.where(np.isfinite(arr), arr, nodata).astype("float32"))
    gdal.GetDriverByName("COG").CreateCopy(str(PROC / name), ds, options=COG)
    print(f"  -> {name}")


qa = {}

# 1. Road speed raster (slowest first, faster classes overwrite)
print("1. Roads")
road = np.zeros((NY, NX), "float32")
for spd in sorted(ROAD_SPEED):
    cls = ",".join(f"'{c}'" for c in ROAD_SPEED[spd])
    r = rasterize(f"SELECT geom FROM osm_roads WHERE fclass IN ({cls})", all_touched=True)
    road[r == 1] = spd
qa["road_cells_pct"] = round(float((road > 0).mean() * 100), 1)

# 2. Land-cover speed
print("2. Land cover")
wc = ref.GetRasterBand(1).ReadAsArray()
lc = np.vectorize(lambda c: LANDCOVER_SPEED.get(int(c), 3.0), otypes=["float32"])(wc)

# 3. Water barriers
print("3. Barriers")
lakes = rasterize("SELECT geom FROM osm_water_areas WHERE fclass IN ('water','reservoir','riverbank')")
names = ",".join(f"'{n}'" for n in BARRIER_RIVERS)
rivers = rasterize(f"SELECT geom FROM osm_waterways WHERE fclass='river' AND name IN ({names})", all_touched=True)
water = (wc == 80) | (lakes == 1) | (rivers == 1)
barrier = water & (road == 0)
qa["water_cells"] = int(water.sum())
qa["barrier_cells"] = int(barrier.sum())
qa["road_crossings_through_water_cells"] = int((water & (road > 0)).sum())

# 4. Slope factor on a 25 m DEM, aggregated to 100 m as mean pace
print("4. Slope (25 m) and Tobler factor")
vrt = str(PROC / "_dem.vrt")
gdal.BuildVRT(vrt, [str(p) for p in sorted((RAW / "copdem").glob("*.tif"))])
dem25 = str(PROC / "_dem_25m.tif")
gdal.Warp(dem25, vrt, dstSRS=WKT, outputBounds=TE, xRes=25, yRes=25, resampleAlg="bilinear",
          outputType=gdal.GDT_Float32, multithread=True, creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
slope25 = str(PROC / "_slope_25m.tif")
gdal.DEMProcessing(slope25, dem25, "slope", slopeFormat="percent", computeEdges=True,
                   creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
sds = gdal.Open(slope25)  # keep a reference, otherwise the band is freed before reading
s = sds.GetRasterBand(1).ReadAsArray().astype("float32") / 100.0  # rise/run
sds = None
# DEM slope is the steepest gradient. In an isotropic model the walking direction is random
# relative to the aspect, and the expected gradient along a random direction is (2/pi) * max.
s = s * (2 / np.pi)
# Roads and paths are graded / zig-zag: cap their effective gradient at 12 %
road25 = rasterize("SELECT geom FROM osm_roads", all_touched=True, res=25)
s = np.where(road25 == 1, np.minimum(s, 0.12), s)
del road25
# Isotropic Tobler: mean of uphill and downhill speed for the same gradient, relative to flat
f =(np.exp(-3.5 * np.abs(s + 0.05)) + np.exp(-3.5 * np.abs(-s + 0.05))) / 2 * 6 / TOBLER_FLAT
pace = 1.0 / f
pace100 = pace.reshape(NY, 4, NX, 4).mean(axis=(1, 3))
slope_factor = 1.0 / pace100
s100 = s.reshape(NY, 4, NX, 4).mean(axis=(1, 3))
qa["slope_mean_pct"] = round(float(s100.mean() * 100), 1)
qa["slope_factor_mean"] = round(float(slope_factor.mean()), 3)
qa["slope_factor_p5_p50_p95"] = [round(float(x), 3) for x in np.percentile(slope_factor, [5, 50, 95])]
for p in [vrt, dem25, slope25]:
    Path(p).unlink()

# 5. Combine
print("5. Combine")
base = np.where(road > 0, road, lc)
speed = base * slope_factor
speed[barrier] = np.nan
# Travel is confined to Rwanda: the OSM extract stops at the border and only Rwandan
# facilities are destinations, so cells outside the country are not traversable
inside = rasterize("SELECT geom FROM adm0_country", all_touched=True)
speed[inside == 0] = np.nan
speed[speed <= 0] = np.nan
friction = 6.0 / speed  # minutes per 100 m cell
save(speed, "walk_speed_kmh_100m.tif")
save(friction, "friction_min_per_cell_100m.tif")
save(slope_factor, "slope_factor_100m.tif")
qa["speed_kmh_p5_p50_p95"] = [round(float(x), 2) for x in np.nanpercentile(speed, [5, 50, 95])]
qa["friction_min_per_cell_p5_p50_p95"] = [round(float(x), 2) for x in np.nanpercentile(friction, [5, 50, 95])]
qa["parameters"] = {"road_speed_kmh": ROAD_SPEED, "landcover_speed_kmh": LANDCOVER_SPEED,
                    "barrier_rivers": BARRIER_RIVERS}
(OUT / "qa_phase2.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in qa.items() if k != "parameters"}, indent=2))
