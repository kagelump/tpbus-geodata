# Licence

The releases hold two separately built layers. Each keeps its own licence, and anything that shows the data must credit both.

## `osm` layer (all of release osm-20261114-v1, and the `osm.*` assets of later releases)

Derived from OpenStreetMap. © OpenStreetMap contributors. Made available under the Open Database License (ODbL) 1.0:
https://opendatacommons.org/licenses/odbl/1-0/

Any use must credit "© OpenStreetMap contributors" (see https://www.openstreetmap.org/copyright). A database derived from it, if made public, must be offered under the ODbL as well.

## `gov` layer (the `gov.*` assets)

Built only from county governments' open data, without OpenStreetMap input, under the Open Government Data License, version 1.0 (政府資料開放授權條款－第1版): https://data.gov.tw/license

Each source's attribution, as the licence requires, is in the release's `manifest.json` under `layers.gov.sources.<region>.attribution`. For release v2-20261211:

- 臺北市政府民政局 2026 臺北市門牌位置數值資料 20261202
- 新北市政府民政局 2026 新北市門牌位置數值資料 (下載於 2026-12-11)
- 南投縣政府 2026 南投縣門牌座標資料 11510

Each is followed by: 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。政府資料開放授權條款：https://data.gov.tw/license

District names for the Taipei and New Taipei codes come from 內政部國土測繪中心, 代碼服務-鄉鎮市區清單(戶政) (https://data.gov.tw/dataset/102011), under the same licence.

## Scripts

The build scripts in this repository are provided as they are, for reproducing the releases.
