"""
02_prepare_layers.py - Phase 1: prepare all analysis layers.

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\02_prepare_layers.py

Steps
  1. Boundaries (geoBoundaries ADM0-2) -> EPSG:32735, validity check -> GeoPackage
  2. Reference grid: 100 m, EPSG:32735, Rwanda extent + 5 km buffer, snapped to 100 m
  3. Rasters aligned to that grid (Cloud Optimized GeoTIFF):
       population (sum resampling, total preserved), DEM (average),
       WorldCover (mode), MAP walking travel time (nearest, validation only)
  4. OSM roads, waterways and water areas -> clipped, reprojected -> GeoPackage
  5. Health facilities: WHO/KEMRI + healthsites.io merged, classified, de-duplicated
  6. QA report -> output/qa_phase1.json
"""

import difflib
import json
import re
import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from osgeo import gdal, ogr, osr
from shapely.geometry import box
from shapely.validation import make_valid

gdal.UseExceptions()
gdal.SetConfigOption("GDAL_NUM_THREADS", "ALL_CPUS")

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
OUT = ROOT / "output"
GPKG = PROC / "rwanda_healthcare.gpkg"
CRS = "EPSG:32735"
RES = 100  # metres
BUFFER = 5000  # metres around the national border
PROC.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

qa = {}


def write_layer(gdf, name):
    gdf.to_file(GPKG, layer=name, driver="GPKG", engine="pyogrio")
    print(f"  -> {name}: {len(gdf)} features")


def fix_geoms(gdf, label):
    invalid = int((~gdf.is_valid).sum())
    if invalid:
        gdf["geometry"] = gdf.geometry.apply(make_valid)
    qa[f"{label}_invalid_geometries_fixed"] = invalid
    return gdf


# ---------------------------------------------------------------------------
# 1. Boundaries
# ---------------------------------------------------------------------------
print("1. Boundaries")
if GPKG.exists():
    GPKG.unlink()
adm = {}
for lvl, name in [("ADM0", "adm0_country"), ("ADM1", "adm1_provinces"), ("ADM2", "adm2_districts")]:
    g = gpd.read_file(RAW / "geoboundaries" / f"geoBoundaries-RWA-{lvl}.geojson").to_crs(CRS)
    g = fix_geoms(g, name)
    g = g.rename(columns={"shapeName": "name", "shapeID": "gb_id"})[["name", "gb_id", "geometry"]]
    g["area_km2"] = (g.area / 1e6).round(1)
    write_layer(g, name)
    adm[lvl] = g
qa["districts_count"] = len(adm["ADM2"])
qa["provinces_count"] = len(adm["ADM1"])
qa["country_area_km2"] = float(adm["ADM0"].area_km2.sum())

# Attach province to each district (largest overlap)
d = gpd.overlay(adm["ADM2"][["name", "geometry"]], adm["ADM1"][["name", "geometry"]].rename(columns={"name": "province"}),
                how="intersection", keep_geom_type=True)
d["a"] = d.area
prov = d.sort_values("a").groupby("name").tail(1).set_index("name")["province"]
adm["ADM2"]["province"] = adm["ADM2"]["name"].map(prov)
write_layer(adm["ADM2"], "adm2_districts")

# ---------------------------------------------------------------------------
# 2. Reference grid
# ---------------------------------------------------------------------------
print("2. Reference grid")
xmin, ymin, xmax, ymax = adm["ADM0"].total_bounds
xmin = np.floor((xmin - BUFFER) / RES) * RES
ymin = np.floor((ymin - BUFFER) / RES) * RES
xmax = np.ceil((xmax + BUFFER) / RES) * RES
ymax = np.ceil((ymax + BUFFER) / RES) * RES
TE = (xmin, ymin, xmax, ymax)
ncol, nrow = int((xmax - xmin) / RES), int((ymax - ymin) / RES)
qa["grid"] = {"crs": CRS, "res_m": RES, "extent": TE, "cols": ncol, "rows": nrow}
print(f"  grid {ncol} x {nrow} cells, extent {TE}")
grid_poly = gpd.GeoDataFrame(geometry=[box(*TE)], crs=CRS)

COG_OPTS = ["COMPRESS=DEFLATE", "PREDICTOR=YES", "BIGTIFF=IF_SAFER", "NUM_THREADS=ALL_CPUS"]


def warp(src, dst, resample, dtype, nodata, src_nodata=None):
    if isinstance(src, (list, tuple)):
        vrt = str(PROC / (Path(dst).stem + "_src.vrt"))
        gdal.BuildVRT(vrt, [str(s) for s in src])
        src = vrt
    gdal.Warp(str(dst), str(src), format="COG", dstSRS=CRS, outputBounds=TE, xRes=RES, yRes=RES,
              targetAlignedPixels=False, resampleAlg=resample, outputType=dtype,
              srcNodata=src_nodata, dstNodata=nodata, multithread=True,
              creationOptions=COG_OPTS, warpOptions=["NUM_THREADS=ALL_CPUS"])
    print(f"  -> {Path(dst).name}")


def band_array(path):
    ds = gdal.Open(str(path))
    b = ds.GetRasterBand(1)
    a = b.ReadAsArray().astype("float64")
    nd = b.GetNoDataValue()
    if nd is not None:
        a[a == nd] = np.nan
    return a


# ---------------------------------------------------------------------------
# 3. Rasters
# ---------------------------------------------------------------------------
print("3. Rasters")
# Population: 'sum' keeps counts when aggregating; re-scaled afterwards so the
# grid total equals the source total exactly (reprojection redistributes cells).
pop_src = RAW / "worldpop" / "rwa_pop_2026_CN_100m_R2025A_v1.tif"
pop_tmp = PROC / "_pop_tmp.tif"
warp(pop_src, pop_tmp, "sum", gdal.GDT_Float32, -9999)
src_total = float(np.nansum(band_array(pop_src)))
a = band_array(pop_tmp)
grid_total = float(np.nansum(a))
a = a * (src_total / grid_total)
ds = gdal.Open(str(pop_tmp))
mem = gdal.GetDriverByName("MEM").CreateCopy("", ds)
mem.GetRasterBand(1).WriteArray(np.where(np.isnan(a), -9999, a).astype("float32"))
gdal.GetDriverByName("COG").CreateCopy(str(PROC / "pop_2026_100m.tif"), mem, options=COG_OPTS)
ds = mem = None
pop_tmp.unlink()
qa["population_source_total"] = round(src_total)
qa["population_grid_total_before_rescale"] = round(grid_total)
qa["population_rescale_factor"] = round(src_total / grid_total, 6)
print("  -> pop_2026_100m.tif")

warp(sorted((RAW / "copdem").glob("*.tif")), PROC / "dem_100m.tif", "average", gdal.GDT_Float32, -9999)
warp(sorted((RAW / "worldcover").glob("*.tif")), PROC / "worldcover_100m.tif", "mode", gdal.GDT_Byte, 0, 0)
warp(RAW / "map" / "map_2020_walking_travel_time_healthcare_rwa.tif",
     PROC / "map_walk_tt_2020_100m.tif", "near", gdal.GDT_Float32, -9999)

# Raster alignment check: identical geotransform, size and CRS
ref = None
align = {}
for f in ["pop_2026_100m.tif", "dem_100m.tif", "worldcover_100m.tif", "map_walk_tt_2020_100m.tif"]:
    ds = gdal.Open(str(PROC / f))
    sig = (ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize,
           osr.SpatialReference(wkt=ds.GetProjection()).GetAuthorityCode(None))
    ref = ref or sig
    align[f] = sig == ref
qa["rasters_aligned"] = align

dem = band_array(PROC / "dem_100m.tif")
qa["dem_min_max_m"] = [float(np.nanmin(dem)), float(np.nanmax(dem))]
qa["dem_nodata_cells"] = int(np.isnan(dem).sum())
wc = band_array(PROC / "worldcover_100m.tif")
vals, cnt = np.unique(wc[~np.isnan(wc)], return_counts=True)
qa["worldcover_classes"] = {int(v): int(c) for v, c in zip(vals, cnt)}
for p in PROC.glob("*_src.vrt"):
    p.unlink()

# ---------------------------------------------------------------------------
# 4. OSM layers
# ---------------------------------------------------------------------------
print("4. OSM")
osm = RAW / "osm" / "rwanda.gpkg"
bbox4326 = tuple(grid_poly.to_crs(4326).total_bounds)
for src_layer, name, cols in [
    ("gis_osm_roads_free", "osm_roads", ["osm_id", "fclass", "name", "bridge", "tunnel"]),
    ("gis_osm_waterways_free", "osm_waterways", ["osm_id", "fclass", "name", "width"]),
    ("gis_osm_water_a_free", "osm_water_areas", ["osm_id", "fclass", "name"]),
]:
    g = gpd.read_file(osm, layer=src_layer, bbox=bbox4326, engine="pyogrio").to_crs(CRS)
    g = g[[c for c in cols if c in g.columns] + ["geometry"]]
    g = fix_geoms(g, name)
    g = gpd.clip(g, grid_poly)
    write_layer(g, name)
    qa[f"{name}_count"] = len(g)
    if name == "osm_roads":
        qa["osm_road_km_by_class"] = (g.assign(km=g.length / 1000).groupby("fclass").km.sum()
                                      .round(0).sort_values(ascending=False).to_dict())

# ---------------------------------------------------------------------------
# 5. Health facilities
# ---------------------------------------------------------------------------
print("5. Health facilities")


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def classify(name, amenity=""):
    n = norm(name)
    if re.search(r"hospital|hopital|\bchu\b|\bchuk\b|\bchub\b|referral", n):
        return "hospital"
    if re.search(r"heal?th ?post|\bpost(e)? de [sd]ante|\bhp\b|alth post", n):
        return "health post"
    if re.search(r"heal?th ?cent|centre de sante|centre sante|\bcs\b|\bhc\b|dispensa", n):
        return "health centre"
    if re.search(r"clinic|clinique|polyclin|medical cent|ivuriro", n):
        return "clinic"
    return "unclassified"


# Core name = name without generic words, used for duplicate matching
GENERIC = r"\b(district|provincial|national|referral|teaching|university|hospital|hopital|health|centre|center|" \
          r"post|poste|de|sante|du|la|le|cs|hp|hc|ps|secondary|clinic|clinique|polyclinic|chu|the|of)\b"


def core(name):
    return re.sub(r"\s+", " ", re.sub(GENERIC, " ", norm(name))).strip()


# WHO / KEMRI
w = pd.read_excel(RAW / "who_kemri" / "SSA_MFL_130219.xlsx")
w = w[w["Country"] == "Rwanda"].copy()
qa["who_rwanda_records"] = len(w)
qa["who_missing_coords"] = int(w[["Lat", "Long"]].isna().any(axis=1).sum())
w = w.dropna(subset=["Lat", "Long"])
w["ftype_src"] = w["Facility type"].str.strip()
w["facility_type"] = w["ftype_src"].map(lambda t: "hospital" if "Hospital" in t
                                       else "health post" if "Post" in t else "health centre")
who = gpd.GeoDataFrame({
    "name": w["Facility name"].str.strip(), "facility_type": w["facility_type"],
    "type_source": w["ftype_src"], "ownership": w["Ownership"], "coord_source": w["LL source"],
    "source": "WHO/KEMRI 2019", "source_id": "who_" + w.index.astype(str)},
    geometry=gpd.points_from_xy(w["Long"], w["Lat"]), crs=4326).to_crs(CRS)
write_layer(who, "facilities_who_kemri_raw")

# healthsites.io (polygons -> representative point)
h = gpd.read_file(RAW / "healthsites" / "rwanda_healthsites.geojson").to_crs(CRS)
qa["healthsites_records"] = len(h)
h["geometry"] = h.geometry.representative_point()
h = h[~h["amenity"].isin(["pharmacy", "dentist", "drugstore"]) &
      ~h["healthcare"].isin(["pharmacy", "laboratory", "dentist", "alternative", "physiotherapist"])].copy()
qa["healthsites_after_removing_pharmacies_labs_dentists"] = len(h)
h["facility_type"] = [classify(n, a) for n, a in zip(h["name"], h["amenity"])]
hs = gpd.GeoDataFrame({
    "name": h["name"].fillna("").str.strip(), "facility_type": h["facility_type"],
    "type_source": "amenity=" + h["amenity"].fillna("") + "; healthcare=" + h["healthcare"].fillna(""),
    "ownership": h["operator_type"].fillna(""), "coord_source": "OSM",
    "source": "healthsites.io/OSM", "source_id": "hs_" + h["osm_type"].astype(str) + h["osm_id"].astype(str)},
    geometry=h.geometry, crs=CRS)
write_layer(hs, "facilities_healthsites_raw")

# Drop exact duplicates inside healthsites (same core name & type within 200 m)
rwanda = adm["ADM0"].geometry.union_all()


def dedupe_internal(g, dist):
    g = g.reset_index(drop=True)
    drop = set()
    sidx = g.sindex
    for i, r in g.iterrows():
        if i in drop:
            continue
        for j in sidx.query(r.geometry.buffer(dist)):
            if j <= i or j in drop:
                continue
            o = g.loc[j]
            if o.facility_type != r.facility_type:
                continue
            a, b = core(o["name"]), core(r["name"])
            same = (a == b) if (a or b) else r.geometry.distance(o.geometry) <= 200
            if same:
                drop.add(j)
    return g.drop(index=list(drop)), len(drop)


# same type + same core name within 3 km (e.g. 'Hospital Rutongo' / 'Rutongo Ditsrict Hospital')
hs, n_int = dedupe_internal(hs, 3000)
qa["healthsites_internal_duplicates_removed"] = n_int
who, n_who = dedupe_internal(who, 3000)
qa["who_internal_duplicates_removed"] = n_who

# Cross-source matching: a healthsites record duplicates a WHO record when
#  - same broad type (or healthsites type unclassified) AND
#  - within 1.5 km with similar core name (ratio >= 0.8), or within 250 m with any name, or
#  - within 10 km with identical core name (WHO coordinates from Geonames can be several km off)
who = who.reset_index(drop=True)
hs = hs.reset_index(drop=True)
wsidx = who.sindex
match_hs = {}
for i, r in hs.iterrows():
    best = None
    for j in wsidx.query(r.geometry.buffer(10000)):
        o = who.loc[j]
        if r.facility_type not in (o.facility_type, "unclassified", "clinic"):
            continue
        dist = r.geometry.distance(o.geometry)
        cr, co = core(r["name"]), core(o["name"])
        ratio = difflib.SequenceMatcher(None, cr, co).ratio() if cr else 0
        ok = (dist <= 1500 and ratio >= 0.8) or (dist <= 250 and r.facility_type != "clinic") \
            or (cr and cr == co and r.facility_type == o.facility_type)
        if ok and (best is None or dist < best[1]):
            best = (j, dist, ratio)
    if best:
        match_hs[i] = best
qa["cross_source_matches"] = len(match_hs)
qa["cross_source_match_median_dist_m"] = float(np.median([m[1] for m in match_hs.values()])) if match_hs else None

# Build merged layer:
#  - every WHO facility; geometry replaced by matched OSM point when WHO coords are not GPS
#  - unmatched healthsites facilities (classified ones only; 'unclassified' kept but flagged)
who["matched_osm_id"] = ""
who["coord_moved_m"] = 0.0
for i, (j, dist, ratio) in match_hs.items():
    if who.at[j, "matched_osm_id"]:
        continue
    who.at[j, "matched_osm_id"] = hs.at[i, "source_id"]
    if str(who.at[j, "coord_source"]).upper() != "GPS":
        who.at[j, "geometry"] = hs.at[i, "geometry"]
        who.at[j, "coord_moved_m"] = round(dist, 1)
new_hs = hs.drop(index=list(match_hs.keys()))
new_hs = new_hs.assign(matched_osm_id="", coord_moved_m=0.0)
merged = pd.concat([who, new_hs], ignore_index=True)
merged = gpd.GeoDataFrame(merged, geometry="geometry", crs=CRS)

# Location check: inside Rwanda (allow 100 m tolerance for border facilities)
merged["in_rwanda"] = merged.geometry.within(rwanda.buffer(100))
qa["facilities_outside_rwanda_removed"] = int((~merged.in_rwanda).sum())
merged = merged[merged.in_rwanda].drop(columns="in_rwanda")
merged["fid_project"] = np.arange(1, len(merged) + 1)
merged["used_as_destination"] = merged.facility_type.isin(["health centre", "hospital"])
merged = merged[["fid_project", "name", "facility_type", "type_source", "ownership", "source", "source_id",
                 "coord_source", "matched_osm_id", "coord_moved_m", "used_as_destination", "geometry"]]
merged = gpd.sjoin(merged, adm["ADM2"][["name", "geometry"]].rename(columns={"name": "district"}),
                   how="left", predicate="within").drop(columns="index_right")
write_layer(merged, "health_facilities")
qa["facilities_merged_by_type"] = merged.facility_type.value_counts().to_dict()
qa["facilities_merged_by_source"] = merged.source.value_counts().to_dict()
qa["facilities_missing_name"] = int((merged.name.fillna("") == "").sum())

(OUT / "qa_phase1.json").write_text(json.dumps(qa, indent=2, default=str), encoding="utf-8")
print(json.dumps(qa, indent=2, default=str))
