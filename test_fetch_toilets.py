import unittest
from unittest.mock import patch

import fetch_toilets


class Response:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class FetchToiletsTests(unittest.TestCase):
    def test_api_key_is_required(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "MOE_CONDA"):
                fetch_toilets.api_key_from_environment()

    def test_fields_are_read_case_insensitively_and_coordinates_validated(self):
        result = fetch_toilets.normalized_record({
            "Latitude": "25.03",
            "LONGITUDE": "121.56",
            "Address": "台北市信義區市府路",
            "Name": "市府公廁",
            "Type": "男廁",
            "TYPE2": "公園",
            "Diaper": "1",
        }, "臺北市")
        self.assertEqual(result["city"], "臺北市")
        self.assertTrue(result["has_diaper"])
        self.assertIsNone(fetch_toilets.normalized_record({
            "latitude": "26", "longitude": "121", "address": "out of range"
        }, "臺北市"))

    def test_same_location_merges_names_types_and_diaper_availability(self):
        records = [
            {"latitude": 25.03, "longitude": 121.56, "address": "市府路1號",
             "name": "臺北市政府大樓男廁", "type": "男廁", "type2": "政府機關", "diaper": "0"},
            {"latitude": 25.030001, "longitude": 121.560001, "address": "市府路1號",
             "name": "市府大樓", "type": "女廁", "type2": "政府機關", "diaper": "1"},
        ]
        merged = fetch_toilets.merge_toilets({"臺北市": records})
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["name"], "市府大樓")
        self.assertEqual(merged[0]["types"], ["女廁", "男廁"])
        self.assertTrue(merged[0]["has_diaper"])

    def test_fetch_paginates_until_short_page(self):
        full_page = [{"latitude": 25, "longitude": 121}] * fetch_toilets.PAGE_SIZE
        responses = [Response({"records": full_page}), Response({"records": [full_page[0]]})]
        calls = []

        def fake_get(url, *, params, timeout):
            calls.append(params.copy())
            return responses.pop(0)

        records = fetch_toilets.fetch_city_records("FAC_P_28", "臺北市", "test-key", get=fake_get)
        self.assertEqual(len(records), 1001)
        self.assertEqual([call["offset"] for call in calls], [0, 1000])
        self.assertTrue(all(call["api_key"] == "test-key" for call in calls))

    def test_request_errors_do_not_include_api_key(self):
        def fake_get(*args, **kwargs):
            raise fetch_toilets.requests.ConnectionError("request URL contains test-secret")

        with self.assertRaises(RuntimeError) as raised:
            fetch_toilets.fetch_city_records("FAC_P_28", "臺北市", "test-secret", get=fake_get)
        self.assertNotIn("test-secret", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
