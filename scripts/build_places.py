#!/usr/bin/env python3
"""Build a static North Taiwan drinking-water and waste-basket dataset."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "飲水機垃圾桶查詢.html"
CONFIG_PATH = ROOT / "scripts" / "sources.config.json"
OUTPUT_PATH = ROOT / "data" / "places.json"
USER_AGENT = "LifeCal-PlacesBuilder/1.1 (+https://github.com/Lobert65/LifeCal)"
OVERPASS_DEFAULTS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
REGION = {
    "taipei": (24.95, 121.45, 25.22, 121.67),
    "newtaipei": (24.68, 121.30, 25.33, 121.85),
    "keelung": (25.05, 121.65, 25.23, 121.85),
    "taoyuan": (24.65, 121.00, 25.13, 121.45),
}
CITY_NAMES = {
    "taipei": "臺北市",
    "newtaipei": "新北市",
    "keelung": "基隆市",
    "taoyuan": "桃園市",
}
TYPE_ALIASES = {
    "water": "drinking_water",
    "drinking_water": "drinking_water",
    "飲水機": "drinking_water",
    "直飲臺": "drinking_water",
    "直飲台": "drinking_water",
    "直飲水": "drinking_water",
    "trash": "waste_basket",
    "waste_basket": "waste_basket",
    "清潔箱": "waste_basket",
    "垃圾桶": "waste_basket",
}
DEFAULT_FIELD_ALIASES = {
    "id": ("id", "編號", "資料編號", "設施編號", "清潔箱編號", "流水號"),
    "name": ("name", "名稱", "設施名稱", "飲水機名稱", "直飲臺名稱", "清潔箱名稱"),
    "type": ("type", "類型", "設施類型", "設備類別"),
    "lat": ("lat", "latitude", "緯度", "y", "wgs84緯度", "twd97緯度"),
    "lng": ("lng", "lon", "longitude", "經度", "x", "wgs84經度", "twd97經度"),
    "city": ("city", "縣市", "縣市名稱", "縣市別"),
    "district": ("district", "行政區", "區", "鄉鎮市區"),
    "address": ("address", "地址", "設置地址", "設置地點", "地點"),
    "note": ("note", "備註", "備考", "說明", "remark", "remarks"),
    "opening_hours": ("opening_hours", "open_hours", "場所開放時間", "開放時間", "場所開放時段", "開放時段"),
}
SOURCE_PRIORITY = {"base": 0, "osm": 1, "gov": 2}
TAIWAN_BOUNDS = (21.5, 119.5, 26.5, 122.5)
REGION_BOUNDS = (24.60, 120.85, 25.40, 122.20)


def warn(message: str) -> None:
    print(f"WARNING: {message}", file=sys.stderr)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalized_key(value: Any) -> str:
    return re.sub(r"[\s_\-()（）/]+", "", str(value or "")).lower()


def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def decode_text(content: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "utf-8", "cp950", "big5"):
        try:
            return content.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("unknown", content, 0, len(content), "CSV is not UTF-8/CP950/Big5")


def find_value(record: dict[str, Any], aliases: tuple[str, ...], key_map: dict[str, str]) -> Any:
    for alias in aliases:
        key = key_map.get(normalized_key(alias))
        if key is not None and record.get(key) not in (None, ""):
            return record[key]
    return None


def parse_base_places() -> list[dict[str, Any]]:
    html = HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r"const\s+BASE_PLACES\s*=\s*\[(.*?)\n\s*\];", html, re.S)
    if not match:
        raise RuntimeError(f"Unable to locate BASE_PLACES in {HTML_PATH}")
    fields = re.compile(
        r'\b(id|type|name|city|note|lat|lng)\s*:\s*'
        r'("(?:\\.|[^"\\])*"|[-+]?\d+(?:\.\d+)?|true|false|null)'
    )
    base = []
    for object_match in re.finditer(r"\{([^{}]*)\}", match.group(1), re.S):
        values: dict[str, Any] = {}
        for field, raw in fields.findall(object_match.group(1)):
            values[field] = json.loads(raw) if raw.startswith('"') else float(raw)
        if {"id", "type", "name", "lat", "lng"} - values.keys():
            continue
        place = normalize_place({
            **values,
            "address": values.get("note", ""),
            "note": values.get("note", ""),
            "source": "base",
            "source_id": values["id"],
        }, default_city=values.get("city", ""))
        if place:
            base.append(place)
    if len(base) != 22:
        raise RuntimeError(f"Expected 22 BASE_PLACES; found {len(base)}")
    if sum(p["type"] == "drinking_water" for p in base) != 12 or sum(
        p["type"] == "waste_basket" for p in base
    ) != 10:
        raise RuntimeError("BASE_PLACES must contain 12 drinking-water and 10 waste-basket entries")
    return base


def city_for_coordinates(lat: float, lng: float, default_city: str = "") -> str:
    south, west, north, east = REGION["keelung"]
    if south <= lat <= north and west <= lng <= east:
        return CITY_NAMES["keelung"]
    south, west, north, east = REGION["taoyuan"]
    if south <= lat <= north and west <= lng <= east:
        return CITY_NAMES["taoyuan"]
    south, west, north, east = REGION["taipei"]
    if south <= lat <= north and west <= lng <= east:
        return CITY_NAMES["taipei"]
    south, west, north, east = REGION["newtaipei"]
    if south <= lat <= north and west <= lng <= east:
        return CITY_NAMES["newtaipei"]
    city = str(default_city or "").strip()
    if "台北" in city:
        return "臺北市"
    if "新北" in city:
        return "新北市"
    if "桃園" in city:
        return "桃園市"
    if "基隆" in city:
        return "基隆市"
    return city or "北北基桃"


def normalize_place(
    raw: dict[str, Any],
    *,
    default_city: str = "",
    source: str | None = None,
    source_id: Any = None,
) -> dict[str, Any] | None:
    lat = parse_number(raw.get("lat"))
    lng = parse_number(raw.get("lng"))
    if lat is None or lng is None:
        return None
    t_south, t_west, t_north, t_east = TAIWAN_BOUNDS
    if not (t_south <= lat <= t_north and t_west <= lng <= t_east):
        return None
    r_south, r_west, r_north, r_east = REGION_BOUNDS
    if not (r_south <= lat <= r_north and r_west <= lng <= r_east):
        return None

    raw_type = str(raw.get("type") or "").strip()
    place_type = TYPE_ALIASES.get(raw_type.lower()) or TYPE_ALIASES.get(raw_type)
    if place_type not in ("drinking_water", "waste_basket"):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        name = "公用飲水機 / 直飲臺" if place_type == "drinking_water" else "行人垃圾桶 / 清潔箱"

    city = city_for_coordinates(lat, lng, str(raw.get("city") or default_city))
    source = source or str(raw.get("source") or "base")
    raw_id = source_id if source_id is not None else raw.get("source_id", raw.get("id", ""))
    source_id_text = str(raw_id or "")
    if not source_id_text:
        stable = f"{place_type}|{lat:.6f}|{lng:.6f}|{name}".encode("utf-8")
        source_id_text = hashlib.sha1(stable).hexdigest()[:16]
    safe_id = re.sub(r"[^A-Za-z0-9._:-]+", "-", source_id_text).strip("-")[:100]
    return {
        "id": f"{source}-{safe_id or hashlib.sha1(source_id_text.encode()).hexdigest()[:12]}",
        "type": place_type,
        "name": name,
        "lat": round(lat, 7),
        "lng": round(lng, 7),
        "city": city,
        "district": str(raw.get("district") or "").strip(),
        "address": str(raw.get("address") or "").strip(),
        "note": str(raw.get("note") or "").strip(),
        "opening_hours": str(raw.get("opening_hours") or "").strip(),
        "source": source,
        "source_id": source_id_text,
        "verified_at": utc_now(),
    }


def records_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("records", "results", "result", "data", "features"):
        value = payload.get(key)
        if isinstance(value, list):
            if key == "features":
                records = []
                for feature in value:
                    if not isinstance(feature, dict):
                        continue
                    record = dict(feature.get("properties") or {})
                    geometry = feature.get("geometry") or {}
                    coordinates = geometry.get("coordinates") or []
                    if len(coordinates) >= 2:
                        record.update({"lng": coordinates[0], "lat": coordinates[1]})
                    records.append(record)
                return records
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = records_from_payload(value)
            if nested:
                return nested
    return []


def parse_csv_bytes(content: bytes) -> tuple[list[dict[str, Any]], str]:
    text, encoding = decode_text(content)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text), dialect=dialect)), encoding


def parse_content(content: bytes, fmt: str = "auto") -> tuple[list[dict[str, Any]], str]:
    if fmt.lower() == "csv" or (
        fmt.lower() == "auto" and b"," in content[:1024] and b"{" not in content[:1024]
    ):
        return parse_csv_bytes(content)
    try:
        payload = json.loads(content.decode("utf-8-sig"))
        return records_from_payload(payload), "json"
    except (UnicodeDecodeError, json.JSONDecodeError):
        if fmt.lower() == "json":
            raise
        return parse_csv_bytes(content)


def request_bytes(url: str, *, data: bytes | None = None, retries: int = 3, timeout: int = 35) -> bytes:
    last_error: Exception | None = None
    for attempt in range(retries):
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json,text/csv,text/plain,*/*",
        }
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504) or attempt + 1 == retries:
                raise
            retry_after = parse_number(error.headers.get("Retry-After"))
            time.sleep(min(retry_after or (2 ** attempt), 10))
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt + 1 == retries:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Request failed: {last_error}")


def resource_urls(payload: Any, base_url: str = "") -> list[str]:
    found: list[str] = []
    url_keys = {
        "url", "download", "downloadurl", "resourceurl", "fileurl",
        "resourcedownloadurl", "downloadlink", "filedownloadurl",
        "檔案下載連結", "資料下載網址", "資料下載連結", "下載網址", "下載連結",
    }

    def trusted_url(value: str) -> str | None:
        candidate = urllib.parse.urljoin(base_url, value.strip())
        parsed = urllib.parse.urlparse(candidate)
        host = (parsed.hostname or "").lower()
        trusted = host == "data.taipei" or host.endswith(".data.taipei") or host.endswith(".gov.tw")
        if parsed.scheme == "https" and trusted:
            return candidate
        return None

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = normalized_key(key)
                is_url_field = normalized in url_keys or any(
                    token in normalized for token in ("download", "resourceurl", "fileurl", "下載", "連結")
                )
                if is_url_field and isinstance(child, str) and child.strip().startswith(("http://", "https://", "/")):
                    candidate = trusted_url(child)
                    if candidate:
                        found.append(candidate)
                else:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    return list(dict.fromkeys(found))


def html_resource_urls(content: bytes, base_url: str) -> list[str]:
    from html.parser import HTMLParser

    class LinkParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.links: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag.lower() != "a":
                return
            href = dict(attrs).get("href")
            if href:
                self.links.append(urllib.parse.urljoin(base_url, href))

    text, _ = decode_text(content)
    parser = LinkParser()
    parser.feed(text)
    allowed = []
    for candidate in parser.links:
        parsed = urllib.parse.urlparse(candidate)
        host = (parsed.hostname or "").lower()
        trusted = host == "data.taipei" or host.endswith(".data.taipei") or host.endswith(".gov.tw")
        filename = parsed.path.lower()
        resource_path = any(token in filename for token in ("/download", "/resource", "/file/"))
        detail_page = "/dataset/detail" in filename
        if (
            trusted
            and parsed.scheme == "https"
            and not detail_page
            and (filename.endswith((".csv", ".json")) or resource_path)
        ):
            allowed.append(candidate)
    return list(dict.fromkeys(allowed))


def has_coordinate_records(rows: list[dict[str, Any]], source: dict[str, Any]) -> bool:
    aliases = source.get("field_aliases") or {}
    lat_aliases = tuple(aliases.get("lat", ())) + DEFAULT_FIELD_ALIASES["lat"]
    lng_aliases = tuple(aliases.get("lng", ())) + DEFAULT_FIELD_ALIASES["lng"]
    for row in rows:
        key_map = {normalized_key(key): key for key in row}
        lat = parse_number(find_value(row, lat_aliases, key_map))
        lng = parse_number(find_value(row, lng_aliases, key_map))
        if lat is not None and lng is not None:
            south, west, north, east = REGION_BOUNDS
            if south <= lat <= north and west <= lng <= east:
                return True
    return False


def load_cache(cache_file: str | None) -> list[dict[str, Any]]:
    if not cache_file:
        return []
    path = (ROOT / cache_file).resolve()
    if ROOT not in path.parents:
        raise ValueError(f"Cache file must remain inside the repository: {cache_file}")
    if not path.exists():
        return []
    content = path.read_bytes()
    if path.suffix.lower() == ".csv":
        return parse_csv_bytes(content)[0]
    try:
        payload = json.loads(content.decode("utf-8-sig"))
        if isinstance(payload, dict) and isinstance(payload.get("records"), list):
            return [row for row in payload["records"] if isinstance(row, dict)]
        return records_from_payload(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return parse_csv_bytes(content)[0]


def save_cache(cache_file: str | None, records: list[dict[str, Any]]) -> None:
    if not cache_file:
        return
    path = (ROOT / cache_file).resolve()
    if ROOT not in path.parents:
        raise ValueError(f"Cache file must remain inside the repository: {cache_file}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"records": records}, ensure_ascii=False), encoding="utf-8")


def fetch_data_taipei(
    source: dict[str, Any],
    api_template: str,
    page_template: str,
) -> tuple[list[dict[str, Any]], str, str]:
    dataset_id = str(source["dataset_id"])
    url = str(source.get("api_url") or api_template).format(dataset_id=dataset_id)
    content = request_bytes(url)
    if content.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        records, parsed_as = [], "metadata"
    else:
        try:
            records, parsed_as = parse_content(content, str(source.get("format", "auto")))
        except Exception:
            records, parsed_as = [], "metadata"
    payload: Any = None
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    if records and has_coordinate_records(records, source):
        pagination = payload.get("result") if isinstance(payload, dict) else None
        page_summary = ""
        if isinstance(pagination, dict):
            total = parse_number(pagination.get("count"))
            limit = parse_number(pagination.get("limit"))
            offset = parse_number(pagination.get("offset")) or 0
            if total is not None and limit is not None and limit > 0:
                total, limit, offset = int(total), int(limit), int(offset)
                page_count = 1
                while offset + len(records) < total:
                    next_offset = offset + len(records)
                    parsed_url = urllib.parse.urlsplit(url)
                    query = urllib.parse.parse_qs(parsed_url.query, keep_blank_values=True)
                    query.update({"limit": [str(limit)], "offset": [str(next_offset)]})
                    page_url = urllib.parse.urlunsplit((
                        parsed_url.scheme,
                        parsed_url.netloc,
                        parsed_url.path,
                        urllib.parse.urlencode(query, doseq=True),
                        parsed_url.fragment,
                    ))
                    page_content = request_bytes(page_url)
                    page_records, _ = parse_content(page_content, str(source.get("format", "auto")))
                    if not page_records or not has_coordinate_records(page_records, source):
                        raise RuntimeError(
                            f"data.taipei pagination returned no valid place records at offset {next_offset}"
                        )
                    records.extend(page_records)
                    page_count += 1
                if offset + len(records) < total:
                    raise RuntimeError(
                        f"data.taipei pagination incomplete: fetched {offset + len(records)}/{total} records"
                    )
                page_summary = f"; fetched {len(records)}/{total} records across {page_count} page(s)"
        print(f"Fetched {source['id']} as direct place records from data.taipei ({parsed_as})")
        return records, "success", f"direct place records from data.taipei API ({parsed_as}){page_summary}"

    urls = resource_urls(payload, url) or html_resource_urls(content, url)
    if not urls and page_template:
        page_url = str(source.get("page_url") or page_template).format(dataset_id=dataset_id)
        try:
            page_content = request_bytes(page_url)
            urls = html_resource_urls(page_content, page_url)
        except Exception as error:
            warn(f"{source['id']} detail-page resource discovery failed: {error}")
    collected: list[dict[str, Any]] = []
    errors = []
    for resource_url in urls:
        try:
            resource_data = request_bytes(resource_url)
            resource_records, _ = parse_content(resource_data, "auto")
            if not resource_records:
                raise ValueError("resource contains no readable rows")
            collected.extend(resource_records)
        except Exception as error:
            errors.append(f"{resource_url}: {error}")
    if collected:
        message = f"downloaded {len(urls) - len(errors)}/{len(urls)} discovered resources"
        if errors:
            message += "; partial failures: " + "; ".join(errors)
            return collected, "partial", message
        return collected, "success", message
    payload_keys = sorted(payload.keys()) if isinstance(payload, dict) else []
    resource_fields: set[str] = set()

    def find_resource_fields(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = normalized_key(key)
                if any(token in normalized for token in ("resource", "download", "file", "url", "下載", "連結")):
                    resource_fields.add(str(key))
                find_resource_fields(child)
        elif isinstance(value, list):
            for child in value:
                find_resource_fields(child)

    find_resource_fields(payload)
    detail = "; ".join(errors) if errors else (
        f"API response had no place coordinates or downloadable resources "
        f"(top-level keys: {payload_keys}; resource-related fields: {sorted(resource_fields)})"
    )
    raise RuntimeError(detail)


def read_source_rows(
    source: dict[str, Any],
    *,
    manual_csv: str | None = None,
    api_template: str,
    page_template: str = "",
) -> tuple[list[dict[str, Any]], str, str]:
    source_id = source["id"]
    if manual_csv:
        path = Path(manual_csv).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"CSV file not found: {path}")
        records, encoding = parse_csv_bytes(path.read_bytes())
        return records, "success", f"manual CSV ({encoding})"

    try:
        if source.get("kind") == "data_taipei":
            rows, state, message = fetch_data_taipei(source, api_template, page_template)
        elif source.get("kind") == "direct":
            url = str(source.get("url") or "").strip()
            if not url:
                raise ValueError("no resource URL configured")
            content = request_bytes(url)
            rows, parsed_as = parse_content(content, str(source.get("format", "auto")))
            if not rows:
                raise ValueError("resource contained no readable data rows")
            return rows, "success", f"downloaded {parsed_as}"
        else:
            raise ValueError(f"unsupported source adapter: {source.get('kind')}")
        if not rows:
            raise ValueError("source returned no data rows")
        return rows, state, message
    except Exception as error:
        try:
            cached = load_cache(source.get("cache_file"))
        except Exception as cache_error:
            raise RuntimeError(f"{error}; local cache failed: {cache_error}") from error
        if cached:
            return cached, "cached", f"live fetch failed; loaded {len(cached)} cached rows ({error})"
        raise


def normalize_records(
    rows: list[dict[str, Any]],
    source: dict[str, Any],
    *,
    origin: str = "gov",
) -> tuple[list[dict[str, Any]], int]:
    configured_aliases = source.get("field_aliases") or {}
    normalized_aliases = {
        field: tuple(configured_aliases.get(field, aliases)) + tuple(
            alias for alias in aliases if alias not in configured_aliases.get(field, [])
        )
        for field, aliases in DEFAULT_FIELD_ALIASES.items()
    }
    results = []
    invalid = 0
    fixed_type = source.get("type")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            invalid += 1
            continue
        key_map = {normalized_key(key): key for key in row}
        values = {
            field: find_value(row, normalized_aliases[field], key_map)
            for field in DEFAULT_FIELD_ALIASES
        }
        place_type = fixed_type or TYPE_ALIASES.get(str(values["type"] or "").strip().lower()) or TYPE_ALIASES.get(
            str(values["type"] or "").strip()
        )
        if not place_type:
            invalid += 1
            continue
        place = normalize_place({
            "type": place_type,
            "name": values["name"],
            "lat": values["lat"],
            "lng": values["lng"],
            "city": values["city"],
            "district": values["district"],
            "address": values["address"],
            "note": values["note"],
            "opening_hours": values["opening_hours"],
        }, default_city=str(source.get("city") or ""), source=origin,
            source_id=values["id"] or f"{source['id']}-{index + 1}")
        if place:
            results.append(place)
        else:
            invalid += 1
    return results, invalid


def overpass_query(bounds: tuple[float, float, float, float]) -> str:
    south, west, north, east = bounds
    box = f"{south},{west},{north},{east}"
    return (
        "[out:json][timeout:45];("
        f'node["amenity"="drinking_water"]({box});'
        f'way["amenity"="drinking_water"]({box});'
        f'node["drinking_water"="yes"]({box});'
        f'way["drinking_water"="yes"]({box});'
        f'node["amenity"="waste_basket"]({box});'
        f'way["amenity"="waste_basket"]({box});'
        ");out center tags;"
    )


def fetch_overpass(endpoints: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    all_places: list[dict[str, Any]] = []
    failures: list[str] = []
    seen: set[str] = set()
    for city_key, bounds in REGION.items():
        query = overpass_query(bounds)
        payload: dict[str, Any] | None = None
        request_errors = []
        for endpoint in endpoints or OVERPASS_DEFAULTS:
            for attempt in range(2):
                try:
                    body = urllib.parse.urlencode({"data": query}).encode()
                    response = request_bytes(endpoint, data=body, retries=1, timeout=45)
                    payload = json.loads(response.decode("utf-8"))
                    break
                except urllib.error.HTTPError as error:
                    request_errors.append(f"{endpoint} HTTP {error.code}")
                    if error.code not in (429, 500, 502, 503, 504) or attempt == 1:
                        break
                    time.sleep(min(parse_number(error.headers.get("Retry-After")) or (2 ** attempt), 8))
                except Exception as error:
                    request_errors.append(f"{endpoint}: {error}")
                    if attempt == 1:
                        break
                    time.sleep(2 ** attempt)
            if payload is not None:
                break
        if payload is None:
            failures.append(f"{CITY_NAMES[city_key]}: {'; '.join(dict.fromkeys(request_errors))}")
            continue

        elements = payload.get("elements", [])
        for element in elements:
            tags = element.get("tags") or {}
            coords = element.get("center") or element
            source_id = f"{element.get('type', 'node')}/{element.get('id')}"
            if source_id in seen:
                continue
            is_water = tags.get("amenity") == "drinking_water" or tags.get("drinking_water") == "yes"
            is_trash = tags.get("amenity") == "waste_basket"
            if not is_water and not is_trash:
                continue
            place_type = "drinking_water" if is_water else "waste_basket"
            raw = {
                "type": place_type,
                "name": tags.get("name") or tags.get("name:zh") or tags.get("operator"),
                "lat": coords.get("lat"),
                "lng": coords.get("lon"),
                "city": tags.get("addr:city") or CITY_NAMES[city_key],
                "district": tags.get("addr:district") or tags.get("addr:suburb") or "",
                "address": " ".join(filter(None, (
                    tags.get("addr:street"), tags.get("addr:housenumber"),
                ))),
                "note": tags.get("description") or tags.get("location") or "",
                "opening_hours": tags.get("opening_hours") or "",
            }
            place = normalize_place(raw, default_city=CITY_NAMES[city_key], source="osm", source_id=source_id)
            if place:
                if tags:
                    place["osm"] = {"tags": tags, "element_type": element.get("type")}
                all_places.append(place)
                seen.add(source_id)
        time.sleep(1)
    return all_places, failures


def distance_m(a: dict[str, Any], b: dict[str, Any]) -> float:
    radius = 6_371_000
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlat = lat2 - lat1
    dlng = math.radians(b["lng"] - a["lng"])
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(hav), math.sqrt(1 - hav))


def merge_places(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(places, key=lambda p: (-SOURCE_PRIORITY.get(p["source"], 0), p["id"]))
    merged: list[dict[str, Any]] = []
    grid: dict[tuple[int, int, str], list[dict[str, Any]]] = defaultdict(list)
    cell_size = 0.0002
    for candidate in ordered:
        lat_cell = int(candidate["lat"] / cell_size)
        lng_cell = int(candidate["lng"] / cell_size)
        nearby = (
            place
            for near_lat in range(lat_cell - 2, lat_cell + 3)
            for near_lng in range(lng_cell - 2, lng_cell + 3)
            for place in grid.get((near_lat, near_lng, candidate["type"]), [])
        )
        duplicate = next((p for p in nearby if distance_m(p, candidate) <= 22), None)
        if duplicate is None:
            merged.append(candidate)
            grid[(lat_cell, lng_cell, candidate["type"])].append(candidate)
            continue
        for field in ("address", "district", "note", "opening_hours"):
            if not duplicate.get(field) and candidate.get(field):
                duplicate[field] = candidate[field]
        if candidate.get("osm"):
            duplicate.setdefault("osm", candidate["osm"])
        duplicate["also_sources"] = sorted(set(duplicate.get("also_sources", [])) | {candidate["source"]})
    return sorted(merged, key=lambda p: (p["type"], p["city"], p["district"], p["name"], p["id"]))


def source_status(name: str, status: str, count: int, message: str) -> dict[str, Any]:
    return {"name": name, "status": status, "count": count, "message": message}


def github_summary(statuses: dict[str, dict[str, Any]], counts: dict[str, int], error: str = "") -> None:
    lines = [
        "## Places data build",
        "",
        "| Source | Status | Records | Details |",
        "| --- | --- | ---: | --- |",
    ]
    for name, result in statuses.items():
        details = str(result.get("message", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{name}` — {result.get('name', name)} | {result['status']} | {result.get('count', 0)} | {details} |")
    lines.extend([
        "",
        f"**Final dataset:** {counts.get('total', 0)} total; "
        f"{counts.get('drinking_water', 0)} drinking-water; {counts.get('waste_basket', 0)} waste-basket.",
    ])
    if error:
        lines.extend(["", f"**Build stopped:** {error}"])
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write("\n".join(lines) + "\n")
        except OSError as write_error:
            warn(f"Could not write GitHub Step Summary: {write_error}")


def load_config() -> dict[str, Any]:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(config.get("sources"), list):
        raise ValueError("sources.config.json must contain a sources array")
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bins-csv", help="Import a local CSV instead of fetching the configured Taipei bins dataset")
    parser.add_argument("--water-csv", help="Import a local CSV instead of fetching the configured Taipei water dataset")
    parser.add_argument("--skip-osm", action="store_true", help="Skip OSM Overpass requests")
    args = parser.parse_args()

    config = load_config()
    base_places = parse_base_places()
    all_places = list(base_places)
    statuses: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    api_template = config.get("data_taipei_api_url", "")
    page_template = config.get("data_taipei_page_url", "")
    manual_files = {"taipei_bins": args.bins_csv, "taipei_water": args.water_csv}

    for source in config["sources"]:
        source_id = source.get("id", "unknown")
        if source.get("kind") == "overpass":
            if not source.get("enabled", False) or args.skip_osm:
                statuses[source_id] = source_status(source.get("name", source_id), "skipped", 0, "disabled or --skip-osm")
                continue
            try:
                osm_places, failures = fetch_overpass(config.get("overpass_endpoints", []))
                all_places.extend(osm_places)
                if failures:
                    message = "; ".join(failures)
                    warnings.append(f"{source_id}: {message}")
                    state = "partial" if osm_places else "failed"
                    statuses[source_id] = source_status(source.get("name", source_id), state, len(osm_places), message)
                else:
                    statuses[source_id] = source_status(source.get("name", source_id), "success", len(osm_places), "all regional queries completed")
            except Exception as error:
                message = str(error)
                warnings.append(f"{source_id}: {message}")
                statuses[source_id] = source_status(source.get("name", source_id), "failed", 0, message)
            continue

        if not source.get("enabled", False):
            statuses[source_id] = source_status(source.get("name", source_id), "skipped", 0, "disabled in sources.config.json")
            continue
        try:
            rows, state, message = read_source_rows(
                source,
                manual_csv=manual_files.get(source_id),
                api_template=api_template,
                page_template=page_template,
            )
            normalized, invalid = normalize_records(rows, source)
            manual_csv = manual_files.get(source_id)
            if not normalized and not manual_csv and state != "cached":
                cached_rows = load_cache(source.get("cache_file"))
                cached_places, cached_invalid = normalize_records(cached_rows, source)
                if cached_places:
                    rows = cached_rows
                    normalized = cached_places
                    invalid = cached_invalid
                    state = "cached"
                    message = "live response had no valid records; local cache used"
            if not normalized:
                raise ValueError(f"no rows had a valid type and North Taiwan coordinates ({invalid} invalid)")
            all_places.extend(normalized)
            if state != "cached":
                save_cache(source.get("cache_file"), rows)
            detail = f"{message}; {invalid} invalid/out-of-region rows skipped" if invalid else message
            statuses[source_id] = source_status(source.get("name", source_id), state, len(normalized), detail)
            if state in ("cached", "partial"):
                warnings.append(f"{source_id}: {message}")
        except Exception as error:
            message = str(error)
            warnings.append(f"{source_id}: {message}")
            statuses[source_id] = source_status(source.get("name", source_id), "failed", 0, message)

    merged = merge_places(all_places)
    counts = {
        "total": len(merged),
        "drinking_water": sum(place["type"] == "drinking_water" for place in merged),
        "waste_basket": sum(place["type"] == "waste_basket" for place in merged),
    }
    for warning in warnings:
        warn(warning)
    previous: dict[str, Any] = {}
    if OUTPUT_PATH.exists():
        try:
            previous = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            warn(f"Existing places.json could not be read: {error}")
    previous_total = previous.get("meta", {}).get("counts", {}).get("total", 0)
    if isinstance(previous_total, int) and previous_total > 0 and counts["total"] < previous_total * 0.5:
        error = f"total places fell from {previous_total} to {counts['total']} (>50% decrease); old file retained"
        warn(error)
        github_summary(statuses, counts, error)
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    previous_by_id = {place.get("id"): place for place in previous.get("places", []) if isinstance(place, dict)}
    for place in merged:
        old = previous_by_id.get(place["id"])
        if old:
            old_compare = {key: value for key, value in old.items() if key != "verified_at"}
            current_compare = {key: value for key, value in place.items() if key != "verified_at"}
            if old_compare == current_compare:
                place["verified_at"] = old.get("verified_at", place["verified_at"])

    generated_at = utc_now()
    previous_meta = previous.get("meta", {})
    if (
        previous.get("places") == merged
        and previous_meta.get("counts") == counts
        and previous_meta.get("sources_status") == statuses
    ):
        generated_at = previous_meta.get("generated_at", generated_at)
    payload = {
        "meta": {
            "generated_at": generated_at,
            "sources_status": statuses,
            "counts": counts,
            "warnings": warnings,
        },
        "places": merged,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    github_summary(statuses, counts)
    print(f"Wrote {OUTPUT_PATH.relative_to(ROOT)}: {counts}")
    for source_id, status in statuses.items():
        print(f"{source_id}: {status['status']} ({status['count']}): {status['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
