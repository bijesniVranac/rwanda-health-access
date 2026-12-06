"""
05_zonal_stats.py - Phase 4: population by travel-time band, national and per district.

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\05_zonal_stats.py

Population cells with no travel time (e.g. on islands or on water cells in the
population grid) are reported separately as 'unreachable'.
Outputs
  output/access_national.csv, output/access_by_district.csv
  GeoPackage layer adm2_access (districts with all indicators, for maps)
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
GPKG = PROC / "rwanda_healthcare.gpkg"
BANDS = [(0, 30, "0_30"), (30, 60, "30_60"), (60, 120, "60_120"), (120, 1e9, "gt120")]


def read(name):
    ds = gdal.Open(str(PROC / name))
    a = ds.GetRasterBand(1).ReadAsArray().astype("float64")
    nd = ds.GetRasterBand(1).GetNoDataValue()
    return np.where(a == nd, np.nan, a), ds


pop, ref = read("pop_2026_100m.tif")
pop = np.nan_to_num(pop)
GT, NX, NY = ref.GetGeoTransform(), ref.RasterXSize, ref.RasterYSize

# District id raster
dist = gpd.read_file(GPKG, layer="adm2_districts").reset_index(drop=True)
dist["did"] = np.arange(1, len(dist) + 1)
mem = gdal.GetDriverByName("MEM").Create("", NX, NY, 1, gdal.GDT_Int16)
mem.SetGeoTransform(GT)
mem.SetProjection(ref.GetProjection())
vec = gdal.OpenEx(str(GPKG))
lyr = vec.ExecuteSQL("SELECT geom, fid FROM adm2_districts")
# Rasterise by order of features: burn did through an attribute-free loop
ogr_ids = [f.GetFID() for f in lyr]
vec.ReleaseResultSet(lyr)
for did, fid in zip(dist.did, ogr_ids):
    l = vec.ExecuteSQL(f"SELECT geom FROM adm2_districts WHERE fid={fid}")
    gdal.RasterizeLayer(mem, [1], l, burn_values=[int(did)])
    vec.ReleaseResultSet(l)
did_r = mem.GetRasterBand(1).ReadAsArray()

rows_nat, results = [], {}
for scen in ["primary", "hospital", "any"]:
    tt, _ = read(f"tt_{scen}_min_100m.tif")
    df = pd.DataFrame({"did": did_r.ravel(), "pop": pop.ravel(), "tt": tt.ravel()})
    df = df[(df["pop"] > 0) & (df.did > 0)]
    df["band"] = pd.cut(df.tt, [b[0] for b in BANDS] + [1e9], right=False, labels=[b[2] for b in BANDS])
    df["band"] = df.band.cat.add_categories("unreachable").fillna("unreachable")
    g = df.pivot_table(index="did", columns="band", values="pop", aggfunc="sum", observed=False).fillna(0)
    g["total"] = g.sum(axis=1)
    # population-weighted mean travel time
    rch = df.dropna(subset=["tt"])
    g["mean_tt_min"] = rch.groupby("did").apply(lambda x: np.average(x.tt, weights=x["pop"]), include_groups=False)
    g = g.add_prefix(f"{scen}_").reset_index()
    results[scen] = g
    nat = df.groupby("band", observed=False)["pop"].sum()
    tot = nat.sum()
    rows_nat.append({"scenario": scen, "population_total": round(tot),
                     **{f"pop_{b}": round(nat[b]) for b in nat.index},
                     **{f"pct_{b}": round(nat[b] / tot * 100, 2) for b in nat.index},
                     "pct_gt30": round(nat[["30_60", "60_120", "gt120"]].sum() / tot * 100, 2),
                     "pct_gt60": round(nat[["60_120", "gt120"]].sum() / tot * 100, 2),
                     "pct_gt120": round(nat["gt120"] / tot * 100, 2),
                     "mean_tt_min": round(np.average(rch.tt, weights=rch["pop"]), 1)})

nat = pd.DataFrame(rows_nat)
nat.to_csv(OUT / "access_national.csv", index=False)

d = dist[["did", "name", "province", "area_km2", "geometry"]]
for g in results.values():
    d = d.merge(g, on="did", how="left")
for s in ["primary", "hospital"]:
    tot = d[f"{s}_total"]
    d[f"{s}_pct_gt30"] = ((d[f"{s}_30_60"] + d[f"{s}_60_120"] + d[f"{s}_gt120"]) / tot * 100).round(1)
    d[f"{s}_pct_gt60"] = ((d[f"{s}_60_120"] + d[f"{s}_gt120"]) / tot * 100).round(1)
    d[f"{s}_pct_gt120"] = (d[f"{s}_gt120"] / tot * 100).round(1)
d["population"] = d["primary_total"].round()
d = d.sort_values("primary_pct_gt60", ascending=False)
d["rank_primary_gt60"] = np.arange(1, len(d) + 1)
num = d.select_dtypes("number").columns
d[num] = d[num].round(1)
d.drop(columns="did").to_file(GPKG, layer="adm2_access", driver="GPKG", engine="pyogrio")
cols = ["rank_primary_gt60", "name", "province", "population", "primary_mean_tt_min", "primary_pct_gt30",
        "primary_pct_gt60", "primary_pct_gt120", "primary_60_120", "primary_gt120",
        "hospital_mean_tt_min", "hospital_pct_gt60", "hospital_pct_gt120"]
d[cols].to_csv(OUT / "access_by_district.csv", index=False)

pd.set_option("display.width", 250)
print(nat.T.to_string())
print(d[cols].to_string(index=False))
