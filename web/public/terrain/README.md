# Mission terrain

Terrain grid used by the Mission tab for height above ground, the route profile and the pre-upload warnings.

## Data

| Item | Value |
|---|---|
| Source | Copernicus DEM GLO-30 (30 m grid, 2021 release), tile `N35_00_E128_00`. Downloadable without an account: `https://copernicus-dem-30m.s3.amazonaws.com/<name>/<name>.tif` |
| Coverage | Latitude 35.079 to 35.479, longitude 128.453 to 128.713 (centre 35.279, 128.583, ±0.2° × ±0.13°). Covers both the school takeoff site (35.181, 128.554) and Bungmyeon eco-park (35.378, 128.612) (2026-11-20). Outside it values are empty and the 3D view draws flat ground at home elevation |
| Format | `dem.bin`: int16 LE, 0.1 m units, rows north to south. In `dem.json`, `lat0`/`lon0` are the centre of the first pixel; spacing 1″ |

## Regenerating

Use [`tools/terrain/make_dem.py`](../../../tools/terrain/make_dem.py). For another area, pass the centre coordinates.

## Notes

- Elevations are relative to EGM2008. At the takeoff site the 30 m grid gives about 36 m; GNSS in the 10/13 flight
  gave 40.2 m (`log_69`).
- It is a radar (X-band) surface, so in forests it reads higher than the ground and lower than the treetops. Power
  lines and pylons are not included. The clearance threshold is `MIS_CLEAR` (10 m).
- Within a single 30 m cell, slopes can differ by tens of metres (30 to 51 m right next to the takeoff site).

## Attribution

© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS
by the European Union and ESA; all rights reserved.
