# 1 in 4 Rwandans live more than an hour's walk from a health centre

Modelled walking access to health facilities in Rwanda: a 100 m cost-distance analysis
of how long 14.7 million people would need to walk to reach the nearest health centre or hospital.

> 🌍 **Interactive web map: [bijesnivranac.github.io/rwanda-health-access](https://bijesnivranac.github.io/rwanda-health-access/)**
> (published with GitHub Pages from the `docs/` folder)

![Final map](output/rwanda_walking_access_A3.png)

**Deliverables**
- Interactive web map: **https://bijesnivranac.github.io/rwanda-health-access/** (source: [`docs/index.html`](docs/index.html), standalone, MapLibre + OpenFreeMap)
- A3 map: [`output/rwanda_walking_access_A3.pdf`](output/rwanda_walking_access_A3.pdf) (300 dpi) and [`.png`](output/rwanda_walking_access_A3.png)
- Tables: [`output/access_national.csv`](output/access_national.csv), [`output/access_by_district.csv`](output/access_by_district.csv), [`output/validation_by_district.csv`](output/validation_by_district.csv)
- Results GeoPackage: [`data/processed/rwanda_healthcare_results.gpkg`](data/processed/rwanda_healthcare_results.gpkg) (districts with all access indicators, merged health facilities, boundaries)
- QGIS project: `rwanda_healthcare.qgz`. Its layers point to the full working GeoPackage and rasters, which are
  not in the repository (too large); re-create them with the scripts below.

## Problem

Rwanda has built one of the densest primary-care networks in Africa, but it is also one of the
hilliest countries on the continent, and most people still reach a clinic on foot.
Straight-line distance hides this: a health centre 3 km away across a valley can be an hour's walk.

**Research question.** How many people in Rwanda live more than 30, 60 and 120 minutes' walk from
the nearest health facility, and which districts are worst served?

**Hypothesis.** Most people live within an hour of a health centre, but the steep western and
southern districts and the sparsely served rural east have the largest share beyond 60 minutes;
walking times to a hospital are far longer.

## Data

| Dataset | Use | Licence |
|---|---|---|
| WorldPop Global2 R2025A, constrained population 2026, 100 m | people per cell | CC BY 4.0 |
| WHO/KEMRI public health facilities in sub-Saharan Africa (Maina et al. 2019) | public facilities | CC BY 4.0 |
| healthsites.io (OpenStreetMap-based), via HDX | newer and private facilities | ODbL |
| OpenStreetMap extract (Geofabrik) | roads, paths, lakes, rivers | ODbL |
| Copernicus DEM GLO-30 | slope | Copernicus DEM licence |
| ESA WorldCover 2021 v200, 10 m | off-road walking speed | CC BY 4.0 |
| geoBoundaries gbOpen ADM0-ADM2 | country, 5 provinces, 30 districts | CC BY 4.0 |
| Malaria Atlas Project 2020 walking-only travel time to healthcare | validation only | CC BY 4.0 |

Full citations, versions and access dates: [`data/raw/SOURCES.md`](data/raw/SOURCES.md).

## Methods

All analysis is in **EPSG:32735 (WGS 84 / UTM 35S)** on one aligned **100 m grid**
(2,369 x 2,082 cells; Rwanda + 5 km).

1. **Preparation** ([`02_prepare_layers.py`](scripts/02_prepare_layers.py))
   - Population warped with `sum` resampling; the national total (14,731,895) is preserved exactly.
   - DEM (`average`), WorldCover (`mode`) and MAP (`nearest`) warped to the same grid; alignment checked.
   - Boundaries and OSM layers reprojected, clipped and checked for invalid geometry (none found).
   - **Facility merge.** 572 WHO/KEMRI records + 865 healthsites records (after removing pharmacies,
     labs and dentists). In Rwanda's OSM most health centres are tagged `amenity=hospital`, so facility
     type is taken from the **name** (health post / health centre / hospital / clinic), not the tag.
     Duplicates are removed when type matches and the "core" name (generic words removed) is similar
     within 1.5 km, identical within 10 km, or any name within 250 m. 389 cross-source duplicates found
     (median offset 28 m); OSM coordinates replace WHO coordinates where WHO was not GPS-based.
     Result: **652 facilities used in the analysis: 547 health centres and 105 hospitals.** Health posts,
     private clinics and unclassified records were identified during the merge and then excluded (see Limitations).
2. **Friction surface** ([`03_friction.py`](scripts/03_friction.py))
   - Base speed: 5 km/h on roads, 4.5 on tracks, 4 on paths and footways (any OSM line crossing the cell);
     off-road by WorldCover class (built-up 5, grassland/bare 3.5, cropland/shrub 3, tree cover 2, wetland 1.5 km/h).
   - Slope: isotropic **Tobler hiking function** computed on a **25 m** DEM and aggregated to 100 m as the
     mean pace, so steep micro-relief is not averaged away. The expected gradient for a random walking
     direction (2/pi x steepest slope) is used, capped at 12 % on roads and paths.
   - Barriers: lakes, reservoirs, river polygons and the five largest rivers, except where a road crosses.
     Travel is confined to Rwanda.
3. **Cost-distance** ([`04_cost_distance.py`](scripts/04_cost_distance.py)): **GRASS `r.cost`** with Knight's
   move through QGIS Processing, for two destination sets: health centre or hospital (main result) and
   hospital only.
4. **Zonal statistics** ([`05_zonal_stats.py`](scripts/05_zonal_stats.py)): population in 0-30, 30-60,
   60-120 and >120 min bands, nationally and per district; population-weighted mean times; district ranking.
5. **Validation** ([`06_validation.py`](scripts/06_validation.py)) against MAP 2020 and published figures.

## Results

**Walking time to the nearest health centre or hospital (population 2026: 14.73 million)**

| Band | People | Share |
|---|---:|---:|
| 0-30 min | 5.61 M | 38.1 % |
| 30-60 min | 5.54 M | 37.6 % |
| 60-120 min | 3.38 M | 23.0 % |
| > 120 min | 0.18 M | 1.2 % |
| **> 60 min** | **3.56 M** | **24.2 %** |

Population-weighted mean: **42 min**. To a **hospital** the picture changes completely:
mean **131 min**, **74 %** of people more than an hour away and **50 %** more than two hours.

**Worst-served districts (share of population > 60 min from a health centre or hospital)**

| Rank | District | Province | Population | Mean time | > 60 min | > 120 min |
|---:|---|---|---:|---:|---:|---:|
| 1 | Ngororero | Western | 409,105 | 66 min | 49.9 % | 10.5 % |
| 2 | Nyamagabe | Southern | 413,078 | 62 min | 46.9 % | 7.8 % |
| 3 | Kirehe | Eastern | 512,526 | 52 min | 43.0 % | 0.4 % |
| 4 | Nyaruguru | Southern | 353,591 | 55 min | 41.0 % | 0.7 % |
| 5 | Karongi | Western | 415,733 | 54 min | 40.7 % | 1.5 % |
| ... | | | | | | |
| 30 | Kicukiro | Kigali | 546,729 | 18 min | 1.7 % | 0.0 % |

The hypothesis holds: the mountainous west and south (Ngororero, Nyamagabe, Nyaruguru, Karongi,
Rutsiro) lead, but the rural east (Kirehe, Ngoma) is also badly served. Full table: `output/access_by_district.csv`.

**Validation**

| | This study | MAP 2020 walking-only | Official / survey |
|---|---:|---:|---:|
| Mean walking time | 42 min | 30 min | 47 min (WHO, 2020) |
| Share < 30 min | 38 % | 54 % | 30 % of households (EICV7, 2023/24) |
| Share > 120 min | 1.2 % | 0.1 % | 7 % of households (EICV7, self-reported) |

The spatial pattern agrees well with MAP (Pearson r = 0.79 on 1 km blocks, n = 22,185), but MAP is
about 14 minutes faster on average and ranks districts differently (Spearman 0.59). The main reason is
resolution: MAP's 1 km grid flattens Rwanda's steep hills, which matter most in the west. Our estimates
sit between MAP and the self-reported survey figures, closer to the official averages.

## Limitations

- **Only health centres and hospitals are included.** Health posts and private clinics are excluded from the
  analysis: Rwanda has opened 1,000+ second-generation health posts since 2019, but only about 165 are mapped
  in the open data used here, so including them would measure mapping coverage rather than access. Because
  health posts offer basic care closer to home, real access to *some* care is better than shown here.
- **Facility list completeness.** WHO/KEMRI dates from 2019. Some newer health centres may be missing or
  duplicated under different names; facility type is inferred from names.
- **Walking only, and modelled.** No motorbike taxis, ambulances or seasonal effects; roads that become
  impassable in rainy seasons are treated as usable all year. Speeds are literature-based assumptions,
  not GPS measurements; the isotropic Tobler model ignores uphill/downhill asymmetry.
- **Population** is a 2026 WorldPop projection, not a census count.
- **Borders.** Travel and destinations are limited to Rwanda; cross-border care (e.g. in Goma or Uganda) is ignored.
- **Barriers.** Only the five largest rivers are barriers; small rivers without a mapped crossing are passable.
- **Self-reported survey times** (EICV7) include waiting and real paths, so they are not directly comparable.

## How it was made

The whole project was carried out by **Claude (Anthropic) working through the QGIS MCP server**,
which connects the AI assistant to a running QGIS 3.44 LTR session, with a human learning GIS directing it.

- The human approved the plan, ran the one download script, and reviewed each phase.
- Claude wrote and ran the Python/PyQGIS scripts in `scripts/` (QGIS Python environment, GDAL, GeoPandas,
  GRASS `r.cost` via `qgis_process`), loaded and styled the layers in QGIS through MCP, built the A3 print
  layout, and exported the PDF/PNG.
- Heavy processing ran as scripts outside the QGIS GUI so QGIS stayed responsive; QGIS was used for
  styling, inspection and the layout.

**Reproduce**

```powershell
python scripts\01_download.py
$q = "C:\Program Files\QGIS 3.44.15\bin\python-qgis-ltr.bat"
& $q scripts\02_prepare_layers.py
& $q scripts\03_friction.py
& $q scripts\04_cost_distance.py
& $q scripts\05_zonal_stats.py
& $q scripts\06_validation.py
& $q scripts\07_map_assets.py
& $q scripts\08_web_map.py
& $q scripts\09_export_results.py
Copy-Item output\web\index.html docs\index.html
```

QA reports for each phase are in `output/qa_phase*.json`.
