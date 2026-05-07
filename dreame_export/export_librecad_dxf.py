#!/usr/bin/env python3
"""Export the original Dreame map as a LibreCAD-friendly DXF in millimeters."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, "/config/custom_components")

from dreame_vacuum.dreame.map import DreameMapVacuumMapManager  # noqa: E402
from dreame_vacuum.dreame.protocol import DreameVacuumProtocol  # noqa: E402


OUT = Path("/config/dreame_export/output")
OUT.mkdir(parents=True, exist_ok=True)


class MinimalMapCapability:
    key = None
    lidar_navigation = True
    local_storage = False
    resources_aes_iv = "YWViZjhjNTJlMjZhNDc2Nw=="
    custom_cleaning_mode = False
    floor_direction_cleaning = False
    floor_material = False
    carpet_material = False
    carpet_type = False
    carpet_tassel = False
    carpet_id = False
    carpet_cleanset_v3 = False
    carpet_cleanset_v2 = False
    mop_pad_unmounting = False
    floor_mats = False
    cleaning_sequence_v2 = False
    cleaning_route = False
    segment_mopping_type = False
    segment_mopping_settings = False
    custom_mopping_route = False
    mopping_settings = False
    mop_clean_frequency = False
    segment_slow_clean_route = True
    furnitures_v3 = False
    furnitures_v2 = False
    extended_furnitures = False
    pet_furniture = False
    area_rotation = False

    def __getattr__(self, name: str) -> bool:
        return False


def load_map():
    protocol = DreameVacuumProtocol(
        username=os.environ["DREAME_USERNAME"],
        password=os.environ["DREAME_PASSWORD"],
        country=os.environ.get("DREAME_COUNTRY", "us"),
        prefer_cloud=True,
        account_type=os.environ.get("DREAME_ACCOUNT_TYPE", "dreame"),
        device_id=os.environ.get("DREAME_DEVICE_ID"),
    )
    if not protocol.cloud.login():
        raise SystemExit("Cloud login failed")

    devices = protocol.cloud.get_devices()["page"]["records"]
    if os.environ.get("DREAME_DEVICE_ID"):
        device = next((d for d in devices if str(d.get("did")) == os.environ["DREAME_DEVICE_ID"]), devices[0])
    else:
        device = devices[0]
    protocol.cloud._uid = device["masterUid"]
    protocol.cloud._did = device["did"]
    protocol.cloud._model = device["model"]
    protocol.cloud.get_device_info()

    manager = DreameMapVacuumMapManager(protocol)
    manager.set_capability(MinimalMapCapability())
    if not manager._request_current_map():
        raise SystemExit("Live map request failed")
    return manager.get_map(0)


def pair(code, value):
    return f"{code}\n{value}\n"


def dxf_header():
    text = "0\nSECTION\n2\nHEADER\n"
    text += pair(9, "$INSUNITS") + pair(70, 4)  # millimeters
    text += pair(9, "$MEASUREMENT") + pair(70, 1)  # metric
    text += "0\nENDSEC\n"
    text += "0\nSECTION\n2\nTABLES\n"
    text += "0\nTABLE\n2\nLAYER\n70\n8\n"
    for name, color in [
        ("EXTERIOR_WALLS", 7),
        ("INTERIOR_BOUNDARIES", 8),
        ("ROOM_CENTERS", 3),
        ("ROOM_LABELS", 7),
        ("SCALE", 1),
    ]:
        text += f"0\nLAYER\n2\n{name}\n70\n0\n62\n{color}\n6\nCONTINUOUS\n"
    text += "0\nENDTAB\n0\nENDSEC\n"
    text += "0\nSECTION\n2\nENTITIES\n"
    return text


def dxf_footer():
    return "0\nENDSEC\n0\nEOF\n"


def add_line(lines, layer, x1, y1, x2, y2):
    lines.append(
        "0\nLINE\n"
        + pair(8, layer)
        + pair(10, round(x1, 3))
        + pair(20, round(y1, 3))
        + pair(30, 0)
        + pair(11, round(x2, 3))
        + pair(21, round(y2, 3))
        + pair(31, 0)
    )


def add_text(lines, layer, text, x, y, height=220):
    safe = str(text).replace("\n", " ")
    lines.append(
        "0\nTEXT\n"
        + pair(8, layer)
        + pair(10, round(x, 3))
        + pair(20, round(y, 3))
        + pair(30, 0)
        + pair(40, height)
        + pair(1, safe)
        + pair(50, 0)
    )


def world_xy(dimensions, x_cell, y_cell):
    grid = dimensions.grid_size
    return dimensions.left + x_cell * grid, dimensions.top + y_cell * grid


def merge_segments(segments):
    by_axis = {}
    for orientation, fixed, start, end in segments:
        if start > end:
            start, end = end, start
        by_axis.setdefault((orientation, fixed), []).append((start, end))

    merged = []
    for (orientation, fixed), spans in by_axis.items():
        spans.sort()
        current_start, current_end = spans[0]
        for start, end in spans[1:]:
            if start <= current_end:
                current_end = max(current_end, end)
            else:
                merged.append((orientation, fixed, current_start, current_end))
                current_start, current_end = start, end
        merged.append((orientation, fixed, current_start, current_end))
    return merged


def boundary_segments(pixel_type, room_ids):
    width, height = pixel_type.shape
    exterior = []
    interior = []

    for x in range(width):
        for y in range(height):
            value = int(pixel_type[x, y])
            if value not in room_ids:
                continue

            neighbors = [
                (-1, 0, "vertical", x, y, y + 1),
                (1, 0, "vertical", x + 1, y, y + 1),
                (0, -1, "horizontal", y, x, x + 1),
                (0, 1, "horizontal", y + 1, x, x + 1),
            ]
            for dx, dy, orientation, fixed, start, end in neighbors:
                nx, ny = x + dx, y + dy
                neighbor = int(pixel_type[nx, ny]) if 0 <= nx < width and 0 <= ny < height else 0
                if neighbor == value:
                    continue
                if neighbor in room_ids:
                    if value < neighbor:
                        interior.append((orientation, fixed, start, end))
                else:
                    exterior.append((orientation, fixed, start, end))
    return merge_segments(exterior), merge_segments(interior)


def draw_segments(lines, layer, dimensions, segments):
    grid = dimensions.grid_size
    for orientation, fixed, start, end in segments:
        if orientation == "vertical":
            x = dimensions.left + fixed * grid
            y1 = dimensions.top + start * grid
            y2 = dimensions.top + end * grid
            add_line(lines, layer, x, y1, x, y2)
        else:
            y = dimensions.top + fixed * grid
            x1 = dimensions.left + start * grid
            x2 = dimensions.left + end * grid
            add_line(lines, layer, x1, y, x2, y)


def main():
    map_data = load_map()
    room_ids = set(map_data.segments.keys())
    exterior, interior = boundary_segments(map_data.pixel_type, room_ids)

    entities = []
    draw_segments(entities, "EXTERIOR_WALLS", map_data.dimensions, exterior)
    draw_segments(entities, "INTERIOR_BOUNDARIES", map_data.dimensions, interior)

    for room_id, segment in map_data.segments.items():
        add_text(entities, "ROOM_LABELS", f"{room_id} {segment.name}", segment.x, segment.y, 220)
        add_line(entities, "ROOM_CENTERS", segment.x - 100, segment.y, segment.x + 100, segment.y)
        add_line(entities, "ROOM_CENTERS", segment.x, segment.y - 100, segment.x, segment.y + 100)

    # 1 meter scale bar.
    scale_x = map_data.dimensions.left
    scale_y = map_data.dimensions.top - 700
    add_line(entities, "SCALE", scale_x, scale_y, scale_x + 1000, scale_y)
    add_text(entities, "SCALE", "1000 mm / 1 m", scale_x, scale_y - 250, 180)

    output = OUT / "floorplan_reference_librecad_mm.dxf"
    output.write_text(dxf_header() + "".join(entities) + dxf_footer(), encoding="ascii")

    summary = {
        "output": str(output),
        "units": "millimeters",
        "source": "original Dreame live map grid, not cleaned raster",
        "grid_size_mm": map_data.dimensions.grid_size,
        "room_count": len(room_ids),
        "exterior_segments": len(exterior),
        "interior_segments": len(interior),
        "note": "Robot map is scaled cleanable-space geometry. Verify against one real wall measurement before treating as architectural truth.",
    }
    (OUT / "floorplan_reference_librecad_mm.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
