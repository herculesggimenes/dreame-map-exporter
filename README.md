# Dreame Map Exporter

Export Dreame robot vacuum lidar maps into files you can use for floorplan work.

This project wraps the excellent [`Tasshack/dreame-vacuum`](https://github.com/Tasshack/dreame-vacuum) Home Assistant integration and uses its internal Dreamehome/Mi Home cloud map code to produce:

- rendered map images
- map metadata and room bounding boxes
- a LibreCAD/QCAD-friendly DXF in real millimeter units
- a simplified cleaned raster reference

It was built for a Dreame X40 Ultra, but should work with devices supported by the upstream integration.

## Privacy Warning

Exported map files reveal your home layout. This repo ignores generated outputs by default. Do not commit `dreame_export/output`, `.env`, raw cloud files, DXF exports, or rendered map images unless you intentionally want them public.

## Requirements

- macOS/Linux with Docker
- a Dreamehome, Xiaomi Home, Movahome, or compatible account
- a supported Dreame vacuum already mapped in the vendor app

## Quick Start

```bash
git clone https://github.com/herculesggimenes/dreame-map-exporter.git
cd dreame-map-exporter

cp .env.example .env
# edit .env with your account credentials and region

./scripts/install_dreame_integration.sh
docker compose up -d
./scripts/export_all.sh
```

Outputs are written to:

```text
dreame_export/output/
```

Important outputs:

- `decoded/live_map.png` - rendered map from the Dreame integration
- `decoded/live_map.valetudo.png` - Valetudo-map-card style PNG with embedded map JSON
- `decoded/live_map_cleaned.png` - simplified raster floorplan reference
- `live_map_summary.json` - map scale, room segments, approximate room bounding boxes
- `floorplan_reference_librecad_mm.dxf` - DXF in millimeters for LibreCAD/QCAD

## Account Settings

Set these in `.env`:

```bash
DREAME_ACCOUNT_TYPE=dreame
DREAME_USERNAME=you@example.com
DREAME_PASSWORD=your-password
DREAME_COUNTRY=us
```

`DREAME_ACCOUNT_TYPE` can be:

- `dreame` for Dreamehome
- `mi` for Xiaomi Home
- `mova` for Movahome

`DREAME_COUNTRY` must match your app/account region. Common values include `us`, `eu`, `cn`, `sg`, `ru`, and `kr` for Dreamehome.

If you have more than one vacuum, set:

```bash
DREAME_DEVICE_ID=your-device-id
```

If omitted, the scripts use the first vacuum found.

## CAD Workflow

Open `floorplan_reference_librecad_mm.dxf` in QCAD or LibreCAD.

The DXF is in millimeters. It includes:

- `EXTERIOR_WALLS`
- `INTERIOR_BOUNDARIES`
- `ROOM_LABELS`
- `ROOM_CENTERS`
- `SCALE`

The robot map is scaled, but it is not architectural truth. It represents cleanable/navigable space. Verify against at least one real wall measurement before using it for renovation or furniture purchases.

## Scale

Dreame map grid cells are `50 mm` in the exported data. The generated DXF uses those millimeter coordinates directly.

The cleaned PNG renderer uses:

```text
5 px = 50 mm
1 px = 10 mm = 1 cm
```

Only measure the PNG if it has not been resized by the viewer. Prefer DXF or JSON for measurements.

## How It Works

The scripts run inside a Home Assistant container so they can import the custom Dreame integration from:

```text
/config/custom_components/dreame_vacuum
```

The exporter logs into the selected cloud, finds the vacuum, requests the current live map, and renders or converts the map data.

## Status

This is an early extraction tool, not a polished application. Expect device-model differences and private upstream APIs to change.

## Credits

This project depends on the map decoding work in [`Tasshack/dreame-vacuum`](https://github.com/Tasshack/dreame-vacuum).
