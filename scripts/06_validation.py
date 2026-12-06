"""
06_validation.py - Phase 5: compare our walking travel time with the Malaria Atlas Project
2020 walking-only travel time to healthcare (Weiss et al. 2020).

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\06_validation.py

Comparison is done on MAP's native ~1 km grid: our 100 m results are averaged
(population-weighted) inside each MAP cell, so the two are compared at the same support.
Outputs: output/validation_vs_map.json, output/validation_by_district.csv
"""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from osgeo import gdal

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
PROC, OUT = ROOT / "data" / "processed", ROOT / "output"
BANDS = [0, 30, 60, 120, 1e9]
LABELS = ["0_30", "30_60", "60_120", "gt120"]


def read(name):
    ds = gdal.Open(str(PROC / name))
    a = ds.GetRasterBand(1).ReadAsArray().astype("float64")
    nd = ds.GetRasterBand(1).GetNoDataValue()
    return np.where(a == nd, np.nan, a)


pop = np.nan_to_num(read("pop_2026_100m.tif"))
ours = read("tt_primary_min_100m.tif")
ours_any = read("tt_any_min_100m.tif")
mapt = read("map_walk_tt_2020_100m.tif")  # MAP resampled (nearest) to our grid
alloc_map = read("map_walk_tt_2020_100m.tif")

m = (pop > 0) & np.isfinite(ours) & np.isfinite(mapt) & (mapt >= 0)
res = {"cells_compared_100m": int(m.sum()), "population_compared": round(float(pop[m].sum()))}


def bands(tt, w):
    h, _ = np.histogram(tt, bins=BANDS, weights=w)
    return {l: round(float(x / w.sum() * 100), 2) for l, x in zip(LABELS, h)}


res["pct_population_by_band"] = {
    "this_study_primary": bands(ours[m], pop[m]),
    "this_study_any": bands(ours_any[m], pop[m]),
    "MAP_2020_walking": bands(mapt[m], pop[m]),
}
res["pop_weighted_mean_min"] = {
    "this_study_primary": round(float(np.average(ours[m], weights=pop[m])), 1),
    "this_study_any": round(float(np.average(ours_any[m], weights=pop[m])), 1),
    "MAP_2020_walking": round(float(np.average(mapt[m], weights=pop[m])), 1),
}

# Aggregate our 100 m result to MAP-like ~1 km blocks (10 x 10 cells), population-weighted
ny, nx = (pop.shape[0] // 10) * 10, (pop.shape[1] // 10) * 10


def block(a, w):
    a, w = a[:ny, :nx], w[:ny, :nx]
    aw = np.where(np.isfinite(a), a * w, 0).reshape(ny // 10, 10, nx // 10, 10).sum(axis=(1, 3))
    ws = np.where(np.isfinite(a), w, 0).reshape(ny // 10, 10, nx // 10, 10).sum(axis=(1, 3))
    return np.where(ws > 0, aw / np.where(ws > 0, ws, 1), np.nan), ws


o1, w1 = block(ours, pop)
p1, _ = block(mapt, pop)
k = np.isfinite(o1) & np.isfinite(p1) & (w1 > 0)
x, y, w = o1[k], p1[k], w1[k]
res["km_blocks_compared"] = int(k.sum())
res["pearson_r_1km"] = round(float(np.corrcoef(x, y)[0, 1]), 3)
rx, ry = pd.Series(x).rank(), pd.Series(y).rank()
res["spearman_rho_1km"] = round(float(np.corrcoef(rx, ry)[0, 1]), 3)
res["median_difference_min_ours_minus_map"] = round(float(np.median(x - y)), 1)
res["pop_weighted_mean_abs_diff_min"] = round(float(np.average(np.abs(x - y), weights=w)), 1)

# District-level comparison of % population > 60 min
dist = gpd.read_file(PROC / "rwanda_healthcare.gpkg", layer="adm2_access")
gt = dist.set_index("name")["primary_pct_gt60"]
from osgeo import ogr  # noqa: E402
ref = gdal.Open(str(PROC / "pop_2026_100m.tif"))
mem = gdal.GetDriverByName("MEM").Create("", ref.RasterXSize, ref.RasterYSize, 1, gdal.GDT_Int16)
mem.SetGeoTransform(ref.GetGeoTransform())
mem.SetProjection(ref.GetProjection())
vec = gdal.OpenEx(str(PROC / "rwanda_healthcare.gpkg"))
names = []
for i, f in enumerate(vec.GetLayerByName("adm2_districts"), start=1):
    names.append(f.GetField("name"))
    l = vec.ExecuteSQL(f"SELECT geom FROM adm2_districts WHERE fid={f.GetFID()}")
    gdal.RasterizeLayer(mem, [1], l, burn_values=[i])
    vec.ReleaseResultSet(l)
did = mem.GetRasterBand(1).ReadAsArray()
rows = []
for i, n in enumerate(names, start=1):
    s = m & (did == i)
    rows.append({"district": n,
                 "ours_pct_gt60": round(float(pop[s & (ours >= 60)].sum() / pop[s].sum() * 100), 1),
                 "map_pct_gt60": round(float(pop[s & (mapt >= 60)].sum() / pop[s].sum() * 100), 1),
                 "ours_mean_min": round(float(np.average(ours[s], weights=pop[s])), 1),
                 "map_mean_min": round(float(np.average(mapt[s], weights=pop[s])), 1)})
vd = pd.DataFrame(rows).sort_values("ours_pct_gt60", ascending=False)
vd.to_csv(OUT / "validation_by_district.csv", index=False)
res["district_spearman_pct_gt60"] = round(float(vd.ours_pct_gt60.rank().corr(vd.map_pct_gt60.rank())), 3)
res["district_spearman_mean_tt"] = round(float(vd.ours_mean_min.rank().corr(vd.map_mean_min.rank())), 3)
top_o = set(vd.nlargest(10, "ours_pct_gt60").district)
top_m = set(vd.nlargest(10, "map_pct_gt60").district)
res["top10_overlap"] = len(top_o & top_m)

(OUT / "validation_vs_map.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
print(json.dumps(res, indent=2))
print(vd.to_string(index=False))
