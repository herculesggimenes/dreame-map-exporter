#!/usr/bin/env python3
"""One-off Dreame cloud map/data exporter.

Run inside the Home Assistant container:
  python /config/dreame_export/export_dreame_map.py
"""

from __future__ import annotations

import base64
import getpass
import json
import logging
import mimetypes
import os
import re
import sys
import time
import zlib
from pathlib import Path
from typing import Any


ROOT = Path("/config/dreame_export")
OUT = ROOT / "output"
RAW = OUT / "raw"
FILES = OUT / "files"
DECODED = OUT / "decoded"

for directory in (OUT, RAW, FILES, DECODED):
    directory.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, "/config/custom_components")

from dreame_vacuum.dreame.map import (  # noqa: E402
    DreameMapVacuumMapManager,
    DreameVacuumMapDataJsonRenderer,
    DreameVacuumMapDecoder,
    DreameVacuumMapRenderer,
)
from dreame_vacuum.dreame.protocol import (  # noqa: E402
    DreameVacuumDreameHomeCloudProtocol,
    DreameVacuumMiHomeCloudProtocol,
    DreameVacuumProtocol,
)
from dreame_vacuum.dreame.types import DIID, DreameVacuumProperty  # noqa: E402


logging.basicConfig(level=logging.WARNING)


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


def safe_name(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return value[:180] or "unnamed"


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True, default=str), encoding="utf-8")


def prompt_country() -> str:
    country = input("Server country [us]: ").strip().lower()
    return country or "us"


def prompt_account_type() -> str:
    if os.environ.get("DREAME_ACCOUNT_TYPE"):
        return os.environ["DREAME_ACCOUNT_TYPE"].strip().lower()

    print("\nAccount type:")
    print("1. Dreamehome Account")
    print("2. Xiaomi Home Account")
    print("3. Movahome Account")
    raw = input("Choose [1]: ").strip()
    return {"2": "mi", "3": "mova"}.get(raw, "dreame")


def login() -> Any:
    print("Use the same account/region that your Dreamehome app uses.")
    account_type = prompt_account_type()
    username = os.environ.get("DREAME_USERNAME") or input("Dreame/Xiaomi username/email/phone: ").strip()
    password = os.environ.get("DREAME_PASSWORD") or getpass.getpass("Password (hidden): ")
    default_country = "us" if account_type in ("dreame", "mova") else "us"
    country = os.environ.get("DREAME_COUNTRY") or input(f"Server country [{default_country}]: ").strip().lower() or default_country

    if account_type == "mi":
        cloud = DreameVacuumMiHomeCloudProtocol(username, password, country)
    else:
        cloud = DreameVacuumDreameHomeCloudProtocol(username, password, account_type=account_type, country=country)
    if cloud.login():
        print("Cloud login OK.")
        return cloud

    if cloud.verification_url:
        print("\n2FA is required.")
        print(f"Open this URL in a browser, complete the verification, then paste the code here:\n{cloud.verification_url}\n")
        code = input("2FA code: ").strip()
        if cloud.verify_code(code):
            print("2FA login OK.")
            return cloud

    if cloud.captcha_img:
        captcha_path = OUT / "captcha.jpg"
        captcha_path.write_bytes(base64.b64decode(cloud.captcha_img))
        print(f"\nCaptcha required. Open this image and type the text: {captcha_path}")
        code = input("Captcha text: ").strip()
        if cloud.verify_captcha(code):
            print("Captcha login OK.")
            return cloud

    raise SystemExit("Login failed. Check account, password, and server country.")


def normalize_devices(devices: Any) -> list[dict[str, Any]]:
    if isinstance(devices, dict):
        records = devices.get("page", {}).get("records")
        if isinstance(records, list):
            return records
        records = devices.get("records")
        if isinstance(records, list):
            return records
    if isinstance(devices, list):
        return [d for d in devices if isinstance(d, dict)]
    return []


def choose_device(devices: Any) -> dict[str, Any]:
    write_json(OUT / "devices.json", devices)
    devices = normalize_devices(devices)
    vacuums = [d for d in devices if ".vacuum." in str(d.get("model", ""))]

    if not vacuums:
        raise SystemExit(f"No vacuum devices found. Wrote full device list to {OUT / 'devices.json'}")

    print("\nVacuum devices:")
    for index, device in enumerate(vacuums, start=1):
        print(
            f"{index}. {device.get('name') or device.get('customName') or device.get('deviceInfo', {}).get('displayName') or '(unnamed)'} | "
            f"{device.get('model')} | did={device.get('did')} | ip={device.get('localip')}"
        )

    if len(vacuums) == 1:
        print("Using the only vacuum found.")
        return vacuums[0]

    while True:
        raw = input(f"Choose device [1-{len(vacuums)}]: ").strip()
        try:
            choice = int(raw)
            if 1 <= choice <= len(vacuums):
                return vacuums[choice - 1]
        except ValueError:
            pass
        print("Invalid choice.")


def configure_cloud_for_device(cloud: Any, device: dict[str, Any]) -> None:
    cloud._uid = device.get("uid")  # The integration stores these internally.
    cloud._did = device.get("did")
    if hasattr(cloud, "_model"):
        cloud._model = device.get("model")
    if hasattr(cloud, "_v3"):
        cloud._v3 = bool("model" in device and "xiaomi.vacuum." in str(device["model"]))
    if hasattr(cloud, "get_device_info"):
        try:
            cloud.get_device_info()
        except Exception:
            pass


def get_aes_iv_for_model(model: str | None) -> str | None:
    return None


def collect_cloud_properties(cloud: Any) -> dict[str, Any]:
    props = {
        "map_data": DreameVacuumProperty.MAP_DATA,
        "object_name": DreameVacuumProperty.OBJECT_NAME,
        "map_list": DreameVacuumProperty.MAP_LIST,
        "recovery_map_list": DreameVacuumProperty.RECOVERY_MAP_LIST,
        "old_map_data": DreameVacuumProperty.OLD_MAP_DATA,
    }

    result: dict[str, Any] = {}
    for name, prop in props.items():
        key = DIID(prop)
        print(f"Fetching {name} ({key})...")
        try:
            value = cloud.get_device_property(key, limit=50, time_start=0)
        except Exception as exc:
            value = {"error": str(exc)}
        result[name] = value
        write_json(RAW / f"{name}.json", value)
    return result


def extract_strings(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, str):
        found.add(value)
        try:
            found.update(extract_strings(json.loads(value)))
        except Exception:
            pass
    elif isinstance(value, dict):
        for child in value.values():
            found.update(extract_strings(child))
    elif isinstance(value, list):
        for child in value:
            found.update(extract_strings(child))
    return found


def object_name_candidates(cloud: Any, raw_props: dict[str, Any]) -> list[str]:
    candidates = {cloud.object_name}
    for name in ("object_name", "map_list", "recovery_map_list"):
        candidates.update(extract_strings(raw_props.get(name)))

    likely = []
    for candidate in candidates:
        if not candidate:
            continue
        if "/" in candidate or candidate.startswith("map") or candidate.endswith(".map"):
            likely.append(candidate)
    return sorted(set(likely))


def normalize_file_url(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("url", "fileUrl", "file_url", "ossUrl", "oss_url"):
            if isinstance(value.get(key), str):
                return value[key]
    return None


def download_map_files(cloud: Any, object_names: list[str]) -> dict[str, Any]:
    downloaded: dict[str, Any] = {}
    print(f"\nTrying {len(object_names)} map object name candidate(s).")

    for object_name in object_names:
        entry: dict[str, Any] = {}
        for kind, url_getter in (
            ("file", cloud.get_file_url),
            ("interim", cloud.get_interim_file_url),
        ):
            try:
                url = url_getter(object_name)
            except Exception as exc:
                entry[kind] = {"error": str(exc)}
                continue

            normalized_url = normalize_file_url(url)
            if not normalized_url:
                entry[kind] = {"url": url}
                continue

            content = cloud.get_file(normalized_url)
            if not content:
                entry[kind] = {"url": normalized_url, "downloaded": False}
                continue

            ext = mimetypes.guess_extension((mimetypes.guess_type(normalized_url)[0] or "").split(";")[0]) or ".bin"
            path = FILES / f"{safe_name(object_name)}.{kind}{ext}"
            path.write_bytes(content)
            entry[kind] = {"url": normalized_url, "downloaded": True, "bytes": len(content), "path": str(path)}
            print(f"Downloaded {kind}: {path} ({len(content)} bytes)")
        downloaded[object_name] = entry

    write_json(OUT / "downloaded_files.json", downloaded)
    return downloaded


def decode_and_render(raw_props: dict[str, Any], model: str | None) -> list[dict[str, Any]]:
    aes_iv = get_aes_iv_for_model(model)
    map_values = []

    for source_name in ("map_data", "old_map_data"):
        for text in extract_strings(raw_props.get(source_name)):
            # Map payloads are long base64-ish strings. Keep this loose because devices vary.
            if len(text) > 120 and re.match(r"^[A-Za-z0-9_+/=,.-]+$", text):
                map_values.append((source_name, text))

    decoded = []
    for index, (source_name, raw_map) in enumerate(map_values, start=1):
        item: dict[str, Any] = {"source": source_name, "index": index}
        try:
            map_data, saved_map = DreameVacuumMapDecoder.decode_map(raw_map, vslam_map=False, iv=aes_iv)
            if map_data:
                item.update(summarize_map(map_data))
                render_outputs(map_data, f"{source_name}_{index}")
            if saved_map:
                item["saved_map"] = summarize_map(saved_map)
                render_outputs(saved_map, f"{source_name}_{index}_saved")
        except Exception as exc:
            item["error"] = str(exc)
        decoded.append(item)

    write_json(OUT / "decoded_summary.json", decoded)
    return decoded


def summarize_point(point: Any) -> dict[str, Any] | None:
    if point is None:
        return None
    return {name: getattr(point, name, None) for name in ("x", "y", "a")}


def summarize_map(map_data: Any) -> dict[str, Any]:
    dimensions = getattr(map_data, "dimensions", None)
    grid_size = getattr(dimensions, "grid_size", None)
    width = getattr(dimensions, "width", None)
    height = getattr(dimensions, "height", None)
    meters = None
    if grid_size and width and height:
        meters = {"width": width * grid_size / 1000, "height": height * grid_size / 1000}

    segments = getattr(map_data, "segments", None) or {}
    segment_summary = {}
    for key, segment in segments.items():
        x0 = getattr(segment, "x0", None)
        y0 = getattr(segment, "y0", None)
        x1 = getattr(segment, "x1", None)
        y1 = getattr(segment, "y1", None)
        bbox_m = None
        if None not in (x0, y0, x1, y1):
            bbox_m = {
                "width": round(abs(x1 - x0) / 1000, 3),
                "height": round(abs(y1 - y0) / 1000, 3),
            }
        segment_summary[str(key)] = {
            "name": getattr(segment, "name", None),
            "type": getattr(segment, "type", None),
            "x": getattr(segment, "x", None),
            "y": getattr(segment, "y", None),
            "bbox_mm": {"x0": x0, "y0": y0, "x1": x1, "y1": y1},
            "approx_bbox_m": bbox_m,
            "neighbors": getattr(segment, "neighbors", None),
        }

    return {
        "map_id": getattr(map_data, "map_id", None),
        "frame_id": getattr(map_data, "frame_id", None),
        "frame_type": getattr(map_data, "frame_type", None),
        "rotation": getattr(map_data, "rotation", None),
        "grid_size_mm": grid_size,
        "image_width_cells": width,
        "image_height_cells": height,
        "approx_bounding_size_m": meters,
        "robot_position": summarize_point(getattr(map_data, "robot_position", None)),
        "charger_position": summarize_point(getattr(map_data, "charger_position", None)),
        "segment_count": len(segments),
        "segments": segment_summary,
    }


def render_outputs(map_data: Any, stem: str) -> None:
    try:
        image_path = DECODED / f"{stem}.png"
        image_path.write_bytes(DreameVacuumMapRenderer().render_map(map_data))
    except Exception as exc:
        (DECODED / f"{stem}.render_error.txt").write_text(str(exc), encoding="utf-8")

    try:
        data_path = DECODED / f"{stem}.valetudo.png"
        data_path.write_bytes(DreameVacuumMapDataJsonRenderer().render_map(map_data))
    except Exception as exc:
        (DECODED / f"{stem}.valetudo_error.txt").write_text(str(exc), encoding="utf-8")


def request_live_map(device: dict[str, Any], account_type: str, username: str, password: str, country: str) -> dict[str, Any]:
    protocol = DreameVacuumProtocol(
        username=username,
        password=password,
        country=country,
        prefer_cloud=True,
        account_type=account_type,
        device_id=device.get("did"),
    )
    if not protocol.cloud.login():
        return {"error": "cloud_login_failed"}

    protocol.cloud._uid = device.get("masterUid") or device.get("uid")
    protocol.cloud._did = device.get("did")
    protocol.cloud._model = device.get("model")
    try:
        protocol.cloud.get_device_info()
    except Exception:
        pass

    manager = DreameMapVacuumMapManager(protocol)
    manager.set_capability(MinimalMapCapability())
    if not manager._request_current_map():
        return {"error": "live_map_request_failed"}

    map_data = manager.get_map(0)
    if map_data is None:
        return {"error": "live_map_empty"}

    render_outputs(map_data, "live_map")
    summary = summarize_map(map_data)
    write_json(OUT / "live_map_summary.json", summary)
    return summary


def main() -> None:
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"Dreame one-off exporter started at {started}")

    cloud = login()
    account_type = getattr(cloud, "_account_type", "mi")
    username = getattr(cloud, "_username", "")
    password = getattr(cloud, "_password", "")
    country = getattr(cloud, "_country", "")
    devices = cloud.get_devices() or []
    device = choose_device(devices)
    configure_cloud_for_device(cloud, device)
    write_json(OUT / "selected_device.json", device)

    print(f"\nSelected: {device.get('name')} ({device.get('model')})")
    raw_props = collect_cloud_properties(cloud)
    candidates = object_name_candidates(cloud, raw_props)
    download_map_files(cloud, candidates)
    decoded = decode_and_render(raw_props, device.get("model"))
    live_summary = request_live_map(device, account_type, username, password, country)

    print("\nDone.")
    print(f"Output folder: {OUT}")
    print(f"Devices: {OUT / 'devices.json'}")
    print(f"Raw cloud properties: {RAW}")
    print(f"Downloaded map files: {FILES}")
    print(f"Decoded/rendered outputs: {DECODED}")
    print(f"Decoded map candidates: {len(decoded)}")
    if "error" in live_summary:
        print(f"Live map request: {live_summary['error']}")
    else:
        print(f"Live map: {OUT / 'live_map_summary.json'}")


if __name__ == "__main__":
    main()
