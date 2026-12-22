import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import build_places


class BuildPlacesTests(unittest.TestCase):
    def test_existing_offline_seed_has_expected_counts(self):
        places = build_places.parse_base_places()
        self.assertEqual(len(places), 22)
        self.assertEqual(sum(p["type"] == "drinking_water" for p in places), 12)
        self.assertEqual(sum(p["type"] == "waste_basket" for p in places), 10)
        self.assertTrue(all(p["source"] == "base" for p in places))

    def test_duplicate_keeps_official_coordinates_and_osm_tags(self):
        official = build_places.normalize_place({
            "id": "official-1", "type": "drinking_water", "name": "中央公園飲水機",
            "lat": 25.0, "lng": 121.5, "address": "中央公園",
        }, source="gov", source_id="official-1")
        osm = build_places.normalize_place({
            "id": "osm-2", "type": "drinking_water", "name": "中央公園 飲水機",
            "lat": 25.00005, "lng": 121.5, "address": "中央公園",
        }, source="osm", source_id="node/2")
        osm["osm"] = {"tags": {"amenity": "drinking_water"}}

        merged = build_places.merge_places([osm, official])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["source"], "gov")
        self.assertEqual(merged[0]["lat"], 25.0)
        self.assertIn("osm", merged[0])

    def test_duplicate_official_sources_merge_optional_fields(self):
        primary = build_places.normalize_place({
            "id": "old-1", "type": "waste_basket", "name": "清潔箱",
            "lat": 25.0, "lng": 121.5,
        }, source="gov", source_id="a-old-1")
        supplemental = build_places.normalize_place({
            "id": "new-1", "type": "waste_basket", "name": "清潔箱",
            "lat": 25.00005, "lng": 121.5, "note": "靠近入口",
        }, source="gov", source_id="z-new-1")

        merged = build_places.merge_places([primary, supplemental])

        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["lat"], 25.0)
        self.assertEqual(merged[0]["note"], "靠近入口")

    def test_dedup_uses_type_and_distance(self):
        drinking = build_places.normalize_place({
            "type": "drinking_water", "name": "中央公園飲水機", "lat": 25.0, "lng": 121.5,
        }, source="gov", source_id="a")
        unrelated = build_places.normalize_place({
            "type": "drinking_water", "name": "捷運出口飲水機", "lat": 25.00005, "lng": 121.5,
        }, source="osm", source_id="b")
        trash = build_places.normalize_place({
            "type": "waste_basket", "name": "中央公園垃圾桶", "lat": 25.0, "lng": 121.5,
        }, source="osm", source_id="c")

        self.assertEqual(len(build_places.merge_places([drinking, unrelated, trash])), 2)

    def test_generic_names_are_still_spatially_deduplicated(self):
        first = build_places.normalize_place({
            "type": "waste_basket", "name": "行人垃圾桶 / 清潔箱", "lat": 25.0, "lng": 121.5,
        }, source="gov", source_id="a")
        second = build_places.normalize_place({
            "type": "waste_basket", "name": "行人垃圾桶 / 清潔箱", "lat": 25.00005, "lng": 121.5,
        }, source="osm", source_id="b")

        self.assertEqual(len(build_places.merge_places([first, second])), 1)

    def test_geojson_coordinates_are_converted_to_lat_lng_fields(self):
        records = build_places.records_from_payload({
            "features": [{
                "properties": {"name": "test"},
                "geometry": {"coordinates": [121.5, 25.0]},
            }],
        })
        self.assertEqual(records[0]["lng"], 121.5)
        self.assertEqual(records[0]["lat"], 25.0)

    def test_csv_falls_back_to_cp950_and_extracts_fields(self):
        content = "名稱,緯度,經度\n飲水機,25.0,121.5\n".encode("cp950")
        records, encoding = build_places.parse_csv_bytes(content)
        self.assertEqual(encoding, "cp950")
        self.assertEqual(records[0]["名稱"], "飲水機")

    def test_manual_bins_csv_runs_through_source_field_adapter(self):
        source = next(s for s in build_places.load_config()["sources"] if s["id"] == "taipei_bins")
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "bins.csv"
            path.write_bytes("資料編號,設施名稱,緯度,經度\nB1,行人清潔箱,25.05,121.52\n".encode("cp950"))
            rows, state, message = build_places.read_source_rows(
                source, manual_csv=str(path), api_template="", page_template=""
            )
        places, invalid = build_places.normalize_records(rows, source)
        self.assertEqual(state, "success")
        self.assertEqual(len(places), 1)
        self.assertEqual(invalid, 0)
        self.assertEqual(places[0]["source"], "gov")

    def test_taipei_sources_import_bin_notes_and_water_opening_hours(self):
        sources = {source["id"]: source for source in build_places.load_config()["sources"]}
        bins, invalid = build_places.normalize_records([{
            "資料編號": "B1", "設施名稱": "行人清潔箱", "緯度": 25.05, "經度": 121.52,
            "備註": "靠近公園入口",
        }], sources["taipei_bins"])
        water, water_invalid = build_places.normalize_records([{
            "資料編號": "W1", "設施名稱": "直飲台", "緯度": 25.05, "經度": 121.52,
            "場所開放時間": "每日 06:00-22:00",
        }], sources["taipei_water"])

        self.assertEqual(invalid, 0)
        self.assertEqual(water_invalid, 0)
        self.assertEqual(bins[0]["note"], "靠近公園入口")
        self.assertEqual(water[0]["opening_hours"], "每日 06:00-22:00")

    def test_taipei_dataset_resource_metadata_fetches_all_csv_resources(self):
        source = next(s for s in build_places.load_config()["sources"] if s["id"] == "taipei_bins")
        api_url = (
            "https://data.taipei/api/v1/dataset/"
            f"{source['dataset_id']}?scope=resourceAquire"
        )
        first_url = "https://data.taipei/dataset/resource/download?id=main.csv"
        second_url = "https://data.taipei/dataset/resource/download?id=attractions.csv"
        metadata = {
            "result": {
                "results": [
                    {"resource_name": "主表", "resource_url": first_url},
                    {"resource_name": "景點商圈周邊清單", "resource_url": second_url},
                ]
            }
        }
        responses = {
            api_url: json.dumps(metadata).encode(),
            first_url: "編號,設施名稱,緯度,經度\nA1,主表清潔箱,25.05,121.52\n".encode(),
            second_url: "編號,設施名稱,緯度,經度\nB1,商圈清潔箱,25.06,121.53\n".encode(),
        }

        with patch.object(build_places, "request_bytes", side_effect=lambda url, **_: responses[url]):
            rows, state, message = build_places.fetch_data_taipei(
                source,
                "https://data.taipei/api/v1/dataset/{dataset_id}?scope=resourceAquire",
                "https://data.taipei/dataset/detail?id={dataset_id}",
            )

        self.assertEqual(state, "success")
        self.assertIn("2/2", message)
        self.assertEqual(len(rows), 2)
        places, invalid = build_places.normalize_records(rows, source)
        self.assertEqual(invalid, 0)
        self.assertEqual({place["name"] for place in places}, {"主表清潔箱", "商圈清潔箱"})

    def test_taipei_api_payload_with_coordinates_is_used_directly(self):
        source = next(s for s in build_places.load_config()["sources"] if s["id"] == "taipei_bins")
        api_url = (
            "https://data.taipei/api/v1/dataset/"
            f"{source['dataset_id']}?scope=resourceAquire"
        )
        payload = {"result": {"results": [
            {"id": "A1", "設施名稱": "API清潔箱", "緯度": 25.05, "經度": 121.52}
        ]}}
        with patch.object(build_places, "request_bytes", return_value=json.dumps(payload).encode()) as request:
            rows, state, message = build_places.fetch_data_taipei(
                source,
                "https://data.taipei/api/v1/dataset/{dataset_id}?scope=resourceAquire",
                "",
            )
        self.assertEqual(len(rows), 1)
        self.assertEqual(state, "success")
        self.assertIn("direct place records", message)
        request.assert_called_once_with(api_url)

    def test_taipei_api_direct_records_fetch_all_pages(self):
        source = next(s for s in build_places.load_config()["sources"] if s["id"] == "taipei_bins")
        api_url = (
            "https://data.taipei/api/v1/dataset/"
            f"{source['dataset_id']}?scope=resourceAquire"
        )
        responses = {
            api_url: json.dumps({"result": {
                "count": 3,
                "limit": 2,
                "offset": 0,
                "results": [
                    {"id": "A1", "設施名稱": "清潔箱一", "緯度": 25.05, "經度": 121.52},
                    {"id": "A2", "設施名稱": "清潔箱二", "緯度": 25.06, "經度": 121.53},
                ],
            }}).encode(),
            api_url + "&limit=2&offset=2": json.dumps({"result": {
                "count": 3,
                "limit": 2,
                "offset": 2,
                "results": [
                    {"id": "A3", "設施名稱": "清潔箱三", "緯度": 25.07, "經度": 121.54},
                ],
            }}).encode(),
        }

        with patch.object(build_places, "request_bytes", side_effect=lambda url, **_: responses[url]) as request:
            rows, state, message = build_places.fetch_data_taipei(
                source,
                "https://data.taipei/api/v1/dataset/{dataset_id}?scope=resourceAquire",
                "",
            )

        self.assertEqual(state, "success")
        self.assertEqual(len(rows), 3)
        self.assertIn("fetched 3/3 records across 2 page(s)", message)
        self.assertEqual(request.call_count, 2)

    def test_resource_discovery_accepts_taipei_download_url_fields(self):
        payload = {
            "result": {
                "results": [{
                    "resource_name": "CSV",
                    "resource_download_url": "https://data.taipei/download?id=abc",
                }]
            }
        }
        self.assertEqual(
            build_places.resource_urls(payload),
            ["https://data.taipei/download?id=abc"],
        )

    def test_detail_html_resource_download_links_without_extensions_are_supported(self):
        content = b"""
        <html><body>
          <a href="/dataset/resource/download?id=main">CSV download</a>
          <a href="/dataset/detail?id=another">another dataset</a>
          <a href="https://evil.example/data.csv">external file</a>
        </body></html>
        """
        links = build_places.html_resource_urls(content, "https://data.taipei/dataset/detail?id=test")
        self.assertEqual(links, ["https://data.taipei/dataset/resource/download?id=main"])

    def test_confirmed_source_ids_and_disabled_adapters_are_configured(self):
        config = build_places.load_config()
        sources = {source["id"]: source for source in config["sources"]}
        self.assertEqual(sources["taipei_bins_legacy"]["dataset_id"], "a835f3ba-7f50-4b0d-91a6-9df128632d1c")
        self.assertEqual(sources["taipei_bins"]["dataset_id"], "267d550f-c6ec-46e0-b8af-fd5a464eb098")
        self.assertEqual(sources["taipei_bins_secondary"]["dataset_id"], "2030d728-9597-437d-81a4-cf2a44c7f114")
        self.assertEqual(sources["taipei_water_legacy"]["dataset_id"], "155999f2-3c5d-486b-af58-d7f4c0b0a4c9")
        self.assertEqual(sources["taipei_water"]["dataset_id"], "52538305-ed23-490c-8f67-3efff2d777c3")
        self.assertFalse(sources["ntpc_tyc_kl_bins"]["enabled"])
        self.assertFalse(sources["moenv_water_ref"]["enabled"])

    def test_invalid_non_taiwan_coordinates_are_rejected(self):
        self.assertIsNone(build_places.normalize_place({
            "type": "drinking_water", "name": "invalid", "lat": 0, "lng": 0,
        }))

    def test_failed_live_sources_warn_but_base_data_is_written(self):
        base_places = build_places.parse_base_places()
        current_data = json.dumps({
            "meta": {"counts": {"total": len(base_places)}},
            "places": base_places,
        })
        with tempfile.TemporaryDirectory(dir=build_places.ROOT) as temp_dir:
            output_path = Path(temp_dir) / "places.json"
            output_path.write_text(current_data, encoding="utf-8")
            with (
                patch.object(build_places, "OUTPUT_PATH", output_path),
                patch.object(build_places, "request_bytes", side_effect=OSError("offline test")),
                patch.object(build_places, "load_cache", return_value=[]),
                patch("sys.argv", ["build_places.py", "--skip-osm"]),
                redirect_stdout(StringIO()),
                redirect_stderr(StringIO()),
            ):
                result = build_places.main()
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(result, 0)
        self.assertEqual(payload["meta"]["counts"]["total"], 22)
        self.assertEqual(payload["meta"]["sources_status"]["taipei_bins"]["status"], "failed")
        self.assertEqual(payload["meta"]["sources_status"]["taipei_water"]["status"], "failed")

    def test_total_drop_over_50_percent_retains_existing_file(self):
        current_data = build_places.OUTPUT_PATH.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(dir=build_places.ROOT) as temp_dir:
            output_path = Path(temp_dir) / "places.json"
            output_path.write_text(current_data, encoding="utf-8")
            with (
                patch.object(build_places, "OUTPUT_PATH", output_path),
                patch.object(build_places, "parse_base_places", return_value=[]),
                patch.object(build_places, "request_bytes", side_effect=OSError("offline test")),
                patch.object(build_places, "load_cache", return_value=[]),
                patch("sys.argv", ["build_places.py", "--skip-osm"]),
                redirect_stdout(StringIO()),
                redirect_stderr(StringIO()),
            ):
                result = build_places.main()

            self.assertEqual(result, 2)
            self.assertEqual(output_path.read_text(encoding="utf-8"), current_data)


if __name__ == "__main__":
    unittest.main()
