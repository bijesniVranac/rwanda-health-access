"""
09_export_results.py - small GeoPackage with the analysis results, for sharing.

The working GeoPackage (data/processed/rwanda_healthcare.gpkg, ~120 MB, mostly OSM roads)
is too large for GitHub and is re-created by scripts 02-05. This exports only the result layers
to data/processed/rwanda_healthcare_results.gpkg.
"""

from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "processed" / "rwanda_healthcare.gpkg"
DST = ROOT / "data" / "processed" / "rwanda_healthcare_results.gpkg"
if DST.exists():
    DST.unlink()
for layer in ["adm2_access", "health_facilities", "adm0_country", "adm1_provinces", "adm2_districts"]:
    g = gpd.read_file(SRC, layer=layer)
    if layer == "health_facilities":  # only the facilities used in the analysis
        g = g[g.facility_type.isin(["health centre", "hospital"])]
    g.to_file(DST, layer=layer, driver="GPKG", engine="pyogrio")
    print(layer, len(g))
print(DST, round(DST.stat().st_size / 1e6, 1), "MB")
