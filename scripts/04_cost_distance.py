"""
04_cost_distance.py - Phase 3: walking travel time to the nearest facility.

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\04_cost_distance.py

Uses GRASS r.cost (Knight's move) through QGIS Processing (qgis_process).
Input cost = friction_min_per_cell_100m.tif (minutes to cross one 100 m cell).

Scenarios (destinations)
  primary   health centres + hospitals (main result)
  hospital  hospitals only
Health posts and private clinics are not destinations: the health-post list is far from
complete (165 mapped of 1,000+), so including them would bias results by mapping coverage.

Facilities that fall on a non-traversable cell (water, outside the mask) are moved to the
nearest traversable cell before the run; the shift is recorded in the QA report.
Outputs (data/processed, COG): tt_<scenario>_min_100m.tif, alloc_<scenario>_100m.tif
"""

import json
import subprocess
from pathlib import Path

import geopandas as gpd
import numpy as np
from osgeo import gdal
from scipy import ndimage

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
PROC, OUT = ROOT / "data" / "processed", ROOT / "output"
TMP = PROC / "_tmp"
TMP.mkdir(exist_ok=True)
GPKG = PROC / "rwanda_healthcare.gpkg"
QP = r"C:\Program Files\QGIS 3.44.15\bin\qgis_process-qgis-ltr.bat"
COG = ["COMPRESS=DEFLATE", "PREDICTOR=YES", "NUM_THREADS=ALL_CPUS"]

SCENARIOS = {
    "primary": ["health centre", "hospital"],
    "hospital": ["hospital"],
}

fr_ds = gdal.Open(str(PROC / "friction_min_per_cell_100m.tif"))
GT, NX, NY, WKT = fr_ds.GetGeoTransform(), fr_ds.RasterXSize, fr_ds.RasterYSize, fr_ds.GetProjection()
fr = fr_ds.GetRasterBand(1).ReadAsArray()
nd = fr_ds.GetRasterBand(1).GetNoDataValue()
valid = fr != nd
# For every cell: row/col of the nearest valid cell (used to snap facilities)
_, (near_r, near_c) = ndimage.distance_transform_edt(~valid, return_indices=True)

fac = gpd.read_file(GPKG, layer="health_facilities")
fac["col"] = ((fac.geometry.x - GT[0]) / GT[1]).astype(int)
fac["row"] = ((fac.geometry.y - GT[3]) / GT[5]).astype(int)
fac["snap_row"] = near_r[fac.row, fac.col]
fac["snap_col"] = near_c[fac.row, fac.col]
fac["snap_m"] = np.hypot(fac.snap_row - fac.row, fac.snap_col - fac.col) * GT[1]

qa = {"facilities_snapped": int((fac.snap_m > 0).sum()),
      "facilities_snapped_max_m": float(fac.snap_m.max())}
region = f"{GT[0]},{GT[0] + NX * GT[1]},{GT[3] + NY * GT[5]},{GT[3]} [EPSG:32735]"


def write(arr, path, dtype, nodata, fmt="GTiff"):
    drv = gdal.GetDriverByName("MEM")
    ds = drv.Create("", NX, NY, 1, dtype)
    ds.SetGeoTransform(GT)
    ds.SetProjection(WKT)
    ds.GetRasterBand(1).SetNoDataValue(nodata)
    ds.GetRasterBand(1).WriteArray(arr)
    gdal.GetDriverByName(fmt).CreateCopy(str(path), ds, options=COG if fmt == "COG" else ["COMPRESS=DEFLATE"])


for name, types in SCENARIOS.items():
    sel = fac[fac.facility_type.isin(types)]
    start = np.zeros((NY, NX), "int32")
    start[sel.snap_row.values, sel.snap_col.values] = sel.fid_project.values
    start_path = TMP / f"start_{name}.tif"
    write(start, start_path, gdal.GDT_Int32, 0)
    cost_tmp, alloc_tmp = TMP / f"cost_{name}.tif", TMP / f"alloc_{name}.tif"
    cmd = [QP, "run", "grass:r.cost", "--",
           f"input={PROC / 'friction_min_per_cell_100m.tif'}", f"start_raster={start_path}",
           "-k=1", "-n=1", "memory=6000",
           f"GRASS_REGION_PARAMETER={region}", "GRASS_REGION_CELLSIZE_PARAMETER=100",
           f"output={cost_tmp}", f"nearest={alloc_tmp}"]
    print(f"r.cost {name}: {len(sel)} destinations")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not cost_tmp.exists():
        print(res.stdout[-3000:], res.stderr[-3000:])
        raise SystemExit(f"r.cost failed for {name}")
    # Convert to COG and keep only traversable cells
    c = gdal.Open(str(cost_tmp)).ReadAsArray().astype("float32")
    c = np.where(valid & np.isfinite(c) & (c >= 0), c, -9999).astype("float32")
    write(c, PROC / f"tt_{name}_min_100m.tif", gdal.GDT_Float32, -9999, "COG")
    a = gdal.Open(str(alloc_tmp)).ReadAsArray().astype("int32")
    a = np.where(valid, a, 0).astype("int32")
    write(a, PROC / f"alloc_{name}_100m.tif", gdal.GDT_Int32, 0, "COG")
    v = c[c >= 0]
    qa[name] = {"destinations": int(len(sel)),
                "tt_min_p50_p90_p99_max": [round(float(x), 1) for x in np.percentile(v, [50, 90, 99, 100])]}
    print(" ", qa[name])

fac[["fid_project", "name", "facility_type", "snap_m"]][fac.snap_m > 0].to_csv(
    OUT / "qa_phase3_snapped_facilities.csv", index=False)
(OUT / "qa_phase3.json").write_text(json.dumps(qa, indent=2), encoding="utf-8")
print(json.dumps(qa, indent=2))
