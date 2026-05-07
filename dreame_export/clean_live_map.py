#!/usr/bin/env python3
"""Render a quieter floorplan-style image from the live Dreame map grid."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, "/config/custom_components")

from dreame_vacuum.dreame.map import DreameMapVacuumMapManager  # noqa: E402
from dreame_vacuum.dreame.protocol import DreameVacuumProtocol  # noqa: E402


OUT = Path("/config/dreame_export/output")
DECODED = OUT / "decoded"
DECODED.mkdir(parents=True, exist_ok=True)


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


ROOM_COLORS = {
    2: (159, 216, 132, 255),  # bathroom
    3: (248, 215, 80, 255),   # utility
    4: (169, 221, 246, 255),  # kitchen
    5: (166, 194, 242, 255),  # corridor
    6: (174, 222, 247, 255),  # bedroom
    7: (247, 218, 83, 255),   # living
}


def load_map():
    username = os.environ["DREAME_USERNAME"]
    password = os.environ["DREAME_PASSWORD"]
    country = os.environ.get("DREAME_COUNTRY", "us")
    account_type = os.environ.get("DREAME_ACCOUNT_TYPE", "dreame")
    device_id = os.environ.get("DREAME_DEVICE_ID")

    protocol = DreameVacuumProtocol(
        username=username,
        password=password,
        country=country,
        prefer_cloud=True,
        account_type=account_type,
        device_id=device_id,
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


def cleanup_mask(pixel_type):
    width, height = pixel_type.shape
    mask = [[int(pixel_type[x, y]) for y in range(height)] for x in range(width)]

    # Remove the small lower-left living-room protrusion visible in the user's crop.
    # Coordinates are map-grid cells, not final image pixels.
    for x in range(0, min(width, 104)):
        for y in range(100, height):
            if mask[x][y] == 7:
                mask[x][y] = 0
    for y in range(0, min(height, 14)):
        mirrored_left_edge = 132 - (2 * y)
        for x in range(0, min(width, mirrored_left_edge)):
            if mask[x][y] == 7:
                mask[x][y] = 0

    # User-marked corrections/noise cleanup from the annotated review.
    for x in range(0, min(width, 54)):
        for y in range(109, min(height, 119)):
            if mask[x][y] not in ROOM_COLORS or mask[x][y] == 6:
                mask[x][y] = 6

    for x in range(138, min(width, 156)):
        for y in range(110, min(height, 119)):
            if mask[x][y] not in ROOM_COLORS or mask[x][y] == 4:
                mask[x][y] = 4

    for x in range(54, min(width, 77)):
        for y in range(100, min(height, 110)):
            if mask[x][y] not in ROOM_COLORS or mask[x][y] == 6:
                mask[x][y] = 6

    for x in range(52, min(width, 75)):
        for y in range(73, min(height, 92)):
            if mask[x][y] not in ROOM_COLORS or mask[x][y] == 6:
                mask[x][y] = 6

    fill_enclosed_noise(mask)
    return mask


def fill_enclosed_noise(mask):
    width = len(mask)
    height = len(mask[0])
    seen = [[False for _ in range(height)] for _ in range(width)]

    for sx in range(width):
        for sy in range(height):
            if seen[sx][sy] or mask[sx][sy] in ROOM_COLORS:
                continue

            stack = [(sx, sy)]
            seen[sx][sy] = True
            component = []
            touches_border = False
            adjacent_rooms = set()

            while stack:
                x, y = stack.pop()
                component.append((x, y))
                if x == 0 or y == 0 or x == width - 1 or y == height - 1:
                    touches_border = True

                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if not (0 <= nx < width and 0 <= ny < height):
                        continue
                    neighbor = mask[nx][ny]
                    if neighbor in ROOM_COLORS:
                        adjacent_rooms.add(neighbor)
                    elif not seen[nx][ny]:
                        seen[nx][ny] = True
                        stack.append((nx, ny))

            if not touches_border and len(adjacent_rooms) == 1 and len(component) <= 650:
                room = next(iter(adjacent_rooms))
                for x, y in component:
                    mask[x][y] = room


def render(mask, scale=5, padding=24):
    width = len(mask)
    height = len(mask[0])
    image = Image.new("RGBA", (width * scale + padding * 2, height * scale + padding * 2), (250, 250, 248, 255))
    draw = ImageDraw.Draw(image)

    for x in range(width):
        for y in range(height):
            value = mask[x][y]
            if value in ROOM_COLORS:
                draw_y = height - 1 - y
                x0 = padding + x * scale
                y0 = padding + draw_y * scale
                draw.rectangle((x0, y0, x0 + scale - 1, y0 + scale - 1), fill=ROOM_COLORS[value])

    boundary = (92, 96, 98, 255)
    internal = (145, 151, 156, 255)
    for x in range(width):
        for y in range(height):
            value = mask[x][y]
            if value not in ROOM_COLORS:
                continue
            draw_y = height - 1 - y
            x0 = padding + x * scale
            y0 = padding + draw_y * scale
            for dx, dy, side in [
                (-1, 0, "left"),
                (1, 0, "right"),
                (0, -1, "top"),
                (0, 1, "bottom"),
            ]:
                nx, ny = x + dx, y + dy
                neighbor = mask[nx][ny] if 0 <= nx < width and 0 <= ny < height else 0
                if neighbor == value:
                    continue
                color = internal if neighbor in ROOM_COLORS else boundary
                if side == "left":
                    draw.line((x0, y0, x0, y0 + scale), fill=color, width=2)
                elif side == "right":
                    draw.line((x0 + scale, y0, x0 + scale, y0 + scale), fill=color, width=2)
                elif side == "top":
                    draw.line((x0, y0 + scale, x0 + scale, y0 + scale), fill=color, width=2)
                else:
                    draw.line((x0, y0, x0 + scale, y0), fill=color, width=2)

    return image


def main():
    map_data = load_map()
    mask = cleanup_mask(map_data.pixel_type)
    image = render(mask)

    cleaned_path = DECODED / "live_map_cleaned.png"
    image.save(cleaned_path)

    summary = {
        "source": "live Dreame map grid",
        "grid_size_mm": map_data.dimensions.grid_size,
        "removed_manual_masks": [
            {
                "segment": 7,
                "name": "Living Room",
                "grid_condition": "x < 104 and y >= 100",
                "reason": "lower-left protrusion marked as outside apartment",
            }
        ],
        "output": str(cleaned_path),
    }
    (OUT / "cleaned_map_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(cleaned_path)


if __name__ == "__main__":
    main()
