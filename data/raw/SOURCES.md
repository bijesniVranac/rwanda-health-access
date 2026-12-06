# Data sources

All raw inputs are downloaded by `scripts/01_download.py`. The exact URLs and the
download timestamp are recorded in `data/raw/download_log.json`.

Access date: 2026-12-06

| # | Dataset | Provider | Version / year | Resolution | License | Folder |
|---|---------|----------|----------------|------------|---------|--------|
| 1 | Population counts, constrained (Global2) | WorldPop, University of Southampton | R2025A v1, epoch 2026 | ~100 m | CC BY 4.0 | `worldpop/` |
| 2 | Public health facilities in sub-Saharan Africa | WHO Global Malaria Programme / KEMRI-Wellcome (Maina et al. 2019) | 13 Feb 2019 master facility list | points | CC BY 4.0 | `who_kemri/` |
| 3 | Rwanda healthsites | healthsites.io (OpenStreetMap-based), via HDX | HDX update 2026-09-29 | points | ODbL 1.0 | `healthsites/` |
| 4 | OpenStreetMap extract (roads, waterways, water bodies) | Geofabrik / OpenStreetMap contributors | latest at download | vector | ODbL 1.0 | `osm/` |
| 5 | Copernicus DEM GLO-30 | ESA / Copernicus, AWS Open Data | 2021 release | 30 m (1 arc-second) | Copernicus DEM licence (free, attribution) | `copdem/` |
| 6 | ESA WorldCover | ESA | 2021 v200 | 10 m | CC BY 4.0 | `worldcover/` |
| 7 | Administrative boundaries ADM0-ADM2 (gbOpen) | geoBoundaries (William & Mary geoLab) | current gbOpen release | vector | CC BY 4.0 | `geoboundaries/` |
| 8 | Walking-only travel time to healthcare; walking-only friction surface (validation only) | Malaria Atlas Project (Weiss et al. 2020) | 2020 | ~1 km | CC BY 4.0 | `map/` |

## Citations

1. WorldPop (2025). Global2 R2025A v1 population counts 2015-2030, 100 m. University of Southampton. doi:10.5258/SOTON/WP00839
2. Maina J., Ouma P.O., Macharia P.M. et al. (2019). A spatial database of health facilities managed by the public health sector in sub Saharan Africa. *Scientific Data* 6, 134. doi:10.1038/s41597-019-0142-2. Data: figshare 7725374.
3. healthsites.io / Global Healthsites Mapping Project. Rwanda Healthsites, Humanitarian Data Exchange (HDX).
4. OpenStreetMap contributors (2026). Rwanda extract, Geofabrik GmbH, https://download.geofabrik.de/africa/rwanda.html
5. European Space Agency (2021). Copernicus Global Digital Elevation Model GLO-30. Distributed via AWS Open Data.
6. Zanaga D. et al. (2022). ESA WorldCover 10 m 2021 v200. doi:10.5281/zenodo.7254221
7. Runfola D. et al. (2020). geoBoundaries: A global database of political administrative boundaries. *PLoS ONE* 15(4): e0231866.
8. Weiss D.J. et al. (2020). Global maps of travel time to healthcare facilities. *Nature Medicine* 26, 1835-1838. doi:10.1038/s41591-020-1059-1

## Notes

- WorldPop epoch 2026 is a modelled projection (current year at time of analysis), not a census count.
- The WHO/KEMRI list is from 2019 and covers public-sector facilities only; healthsites/OSM adds
  more recent and private facilities. The two are merged and de-duplicated in Phase 1.
- MAP layers are used only to validate our own model, not as inputs.
