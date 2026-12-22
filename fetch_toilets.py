#!/usr/bin/env python3
"""Fetch, clean, and merge North Taiwan public toilet data."""

from __future__ import annotations

import datetime as dt
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import requests


API_URL = "https://data.moenv.gov.tw/api/v2/{dataset_id}"
PAGE_SIZE = 1000
OUTPUT_PATH = Path(__file__).resolve().parent / "data" / "toilets.json"
CITIES = (
    ("FAC_P_28", "臺北市"),
    ("FAC_P_21", "新北市"),
    ("FAC_P_18", "基隆市"),
    ("FAC_P_16", "桃園市"),
)


def api_key_from_environment() -> str:
    api_key = os.environ.get("MOE_CONDA", "").strip()
    if not api_key:
        raise ValueError("缺少環境變數 MOE_CONDA，請設定環境部 Open Data API Key。")
    return api_key


def field_value(record: dict[str, Any], *names: str) -> Any:
    values = {str(key).casefold(): value for key, value in record.items()}
    for name in names:
        value = values.get(name.casefold())
        if value is not None and str(value).strip():
            return value
    return None


def parse_coordinate(value: Any) -> float | None:
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def records_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [record for record in payload if isinstance(record, dict)]
    if not isinstance(payload, dict):
        raise ValueError("環境部 API 回傳格式錯誤：預期 JSON object 或 records 陣列。")
    records = payload.get("records")
    if records is None and isinstance(payload.get("result"), dict):
        records = payload["result"].get("records")
    if records is None and isinstance(payload.get("result"), list):
        records = payload["result"]
    if records is None:
        raise ValueError("環境部 API 回應缺少 records 欄位。")
    if not isinstance(records, list):
        raise ValueError("環境部 API 的 records 欄位不是陣列。")
    return [record for record in records if isinstance(record, dict)]


def fetch_city_records(
    dataset_id: str,
    city: str,
    api_key: str,
    *,
    get: Callable[..., Any] = requests.get,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    offset = 0
    while True:
        try:
            response = get(
                API_URL.format(dataset_id=dataset_id),
                params={
                    "api_key": api_key,
                    "limit": PAGE_SIZE,
                    "offset": offset,
                    "format": "json",
                },
                timeout=60,
            )
        except requests.RequestException as error:
            raise RuntimeError(f"{city}公廁資料連線失敗（{type(error).__name__}）。") from None
        if response.status_code >= 400:
            raise RuntimeError(f"{city}公廁資料下載失敗（HTTP {response.status_code}）。")
        try:
            page = records_from_payload(response.json())
        except (ValueError, json.JSONDecodeError) as error:
            raise RuntimeError(f"{city}公廁資料回應無法解析：{error}") from error
        records.extend(page)
        if not page or len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return records


def normalized_record(record: dict[str, Any], city: str) -> dict[str, Any] | None:
    lat = parse_coordinate(field_value(record, "latitude", "lat"))
    lng = parse_coordinate(field_value(record, "longitude", "lng", "lon"))
    if lat is None or lng is None or not (21.5 < lat < 25.5 and 119.5 < lng < 122.5):
        return None
    address = str(field_value(record, "address") or "").strip()
    name = str(field_value(record, "name") or "").strip()
    toilet_type = str(field_value(record, "type") or "").strip()
    place_type = str(field_value(record, "type2") or "").strip()
    try:
        has_diaper = float(str(field_value(record, "diaper") or 0).strip()) > 0
    except ValueError:
        has_diaper = False
    return {
        "city": city,
        "name": name,
        "address": address,
        "lat": lat,
        "lng": lng,
        "type": toilet_type,
        "place_type": place_type,
        "has_diaper": has_diaper,
    }


def merge_toilets(city_records: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[float, float, str], list[dict[str, Any]]] = {}
    for city, records in city_records.items():
        for record in records:
            toilet = normalized_record(record, city)
            if toilet is None:
                continue
            key = (round(toilet["lat"], 5), round(toilet["lng"], 5), toilet["address"])
            grouped.setdefault(key, []).append(toilet)

    toilets = []
    for entries in grouped.values():
        names = [entry["name"] for entry in entries if entry["name"]]
        place_types = [entry["place_type"] for entry in entries if entry["place_type"]]
        toilets.append({
            "city": entries[0]["city"],
            "name": min(names, key=lambda value: (len(value), value)) if names else "",
            "address": entries[0]["address"],
            "lat": entries[0]["lat"],
            "lng": entries[0]["lng"],
            "types": sorted({entry["type"] for entry in entries if entry["type"]}),
            "place_type": Counter(place_types).most_common(1)[0][0] if place_types else "",
            "has_diaper": any(entry["has_diaper"] for entry in entries),
        })
    return sorted(toilets, key=lambda toilet: (toilet["city"], toilet["name"], toilet["address"]))


def main() -> int:
    api_key = api_key_from_environment()
    city_records: dict[str, list[dict[str, Any]]] = {}
    for dataset_id, city in CITIES:
        city_records[city] = fetch_city_records(dataset_id, city, api_key)
        print(f"{city}：抓取 {len(city_records[city])} 筆")

    toilets = merge_toilets(city_records)
    payload = {
        "meta": {
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "counts_by_city": {
                city: sum(
                    normalized_record(record, city) is not None
                    for record in records
                )
                for city, records in city_records.items()
            },
            "total": len(toilets),
        },
        "toilets": toilets,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"公廁點位合併後共 {len(toilets)} 筆")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
