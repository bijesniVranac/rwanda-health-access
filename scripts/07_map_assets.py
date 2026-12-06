"""
07_map_assets.py - Phase 6: supporting assets for the final layout.

Runs in the QGIS Python environment:
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" scripts\\07_map_assets.py

  output/chart_population_by_band.svg  - bar chart of population by walking-time band
  data/processed/hillshade_100m.tif    - muted relief for the map background
  data/processed/rwanda_healthcare.gpkg: africa_countries (locator map)
"""

from pathlib import Path

import geopandas as gpd
import matplotlib
import pandas as pd
from osgeo import gdal

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

gdal.UseExceptions()
ROOT = Path(__file__).resolve().parents[1]
PROC, OUT = ROOT / "data" / "processed", ROOT / "output"

# --- Bar chart -------------------------------------------------------------
nat = pd.read_csv(OUT / "access_national.csv").set_index("scenario").loc["primary"]
bands = ["0_30", "30_60", "60_120", "gt120"]
labels = ["0–30", "30–60", "60–120", ">120"]
colors = ["#fde725", "#5ec962", "#21918c", "#3b528b"]  # same viridis steps as the map
vals = [nat[f"pop_{b}"] / 1e6 for b in bands]
pct = [nat[f"pct_{b}"] for b in bands]

plt.rcParams.update({"font.family": "Segoe UI", "font.size": 9, "svg.fonttype": "none"})
fig, ax = plt.subplots(figsize=(5.1, 2.35), dpi=300)
bars = ax.bar(labels, vals, color=colors, edgecolor="#444444", linewidth=0.4, width=0.68)
for b, v, p in zip(bars, vals, pct):
    ax.text(b.get_x() + b.get_width() / 2, v + 0.12, f"{v:.1f} M\n{p:.0f}%", ha="center", va="bottom",
            fontsize=8.5, color="#222222", linespacing=1.1)
ax.set_ylim(0, max(vals) * 1.42)
ax.set_xlabel("Walking time to nearest health centre or hospital (minutes)", fontsize=8.5, color="#333333")
ax.set_ylabel("People (millions)", fontsize=8.5, color="#333333")
for s in ["top", "right"]:
    ax.spines[s].set_visible(False)
for s in ["left", "bottom"]:
    ax.spines[s].set_color("#888888")
ax.tick_params(colors="#333333", labelsize=8.5)
ax.yaxis.grid(True, color="#e5e5e5", linewidth=0.5)
ax.set_axisbelow(True)
fig.tight_layout(pad=0.3)
fig.savefig(OUT / "chart_population_by_band.svg", transparent=True)
fig.savefig(OUT / "chart_population_by_band.png", transparent=True)
print("chart ok")

# --- Hillshade -------------------------------------------------------------
gdal.DEMProcessing(str(PROC / "hillshade_100m.tif"), str(PROC / "dem_100m.tif"), "hillshade",
                   zFactor=1.5, multiDirectional=True, computeEdges=True,
                   format="COG", creationOptions=["COMPRESS=DEFLATE"])
print("hillshade ok")

# --- Locator: African countries from the QGIS bundled world map ------------
wm = r"C:\Program Files\QGIS 3.44.15\apps\qgis-ltr\resources\data\world_map.gpkg"
import pyogrio  # noqa: E402
lyr = [l for l, _ in pyogrio.list_layers(wm) if "countr" in l.lower()][0]
w = gpd.read_file(wm, layer=lyr)
col = [c for c in w.columns if c.lower() in ("continent", "region_un")]
afr = w[w[col[0]] == "Africa"] if col else w.cx[-20:55, -36:38]
afr = afr.to_crs("ESRI:102022")  # Africa Albers Equal Area Conic
afr.to_file(PROC / "rwanda_healthcare.gpkg", layer="africa_countries", driver="GPKG", engine="pyogrio")
print("africa ok", len(afr), list(afr.columns)[:12])
