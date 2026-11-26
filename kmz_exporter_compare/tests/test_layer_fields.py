# -*- coding: utf-8 -*-
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from compare_core import layer_field_issues, layer_path_issues


class LayerFieldIssuesTests(unittest.TestCase):
    def test_only_sides_and_order(self):
        qgis = {
            "Roads": ["id", "name", "type"],
            "OnlyQ": ["a"],
        }
        kmz = {
            "Roads": ["id", "type", "name"],
            "OnlyK": ["b"],
        }
        issues = layer_field_issues(qgis, kmz)
        kinds = sorted(item["kind"] for item in issues)
        self.assertIn("only_qgis", kinds)
        self.assertIn("only_kmz", kinds)
        self.assertIn("field_order", kinds)
        order = [item for item in issues if item["kind"] == "field_order"][0]
        self.assertEqual(order["layer"], "Roads")
        self.assertIn("QGIS:", order["detail"])
        self.assertIn("KMZ:", order["detail"])

    def test_field_presence(self):
        qgis = {"A": ["x", "y"]}
        kmz = {"A": ["x", "z"]}
        issues = layer_field_issues(qgis, kmz)
        kinds = {item["kind"]: item["detail"] for item in issues}
        self.assertEqual(kinds["fields_only_qgis"], "y")
        self.assertEqual(kinds["fields_only_kmz"], "z")

    def test_all_match(self):
        qgis = {"A": ["id", "name"]}
        kmz = {"a": ["id", "name"]}
        self.assertEqual(layer_field_issues(qgis, kmz), [])


class LayerPathIssuesTests(unittest.TestCase):
    def test_matched_group_is_silent_and_same_names_stay_apart(self):
        groups = {("group1",), ("group1", "sub")}
        layers = {
            ("group1", "AG01"): ["Name", "id"],
            ("group2", "AG01"): ["Name"],
        }
        issues = layer_path_issues(
            groups,
            layers,
            {("group1",), ("group1", "sub")},
            {
                ("group1", "AG01"): ["Name", "id"],
                ("group2", "AG01"): ["Name"],
            },
        )
        self.assertEqual(issues, [])

    def test_unmatched_group_and_qgis_only_fields_are_not_listed(self):
        issues = layer_path_issues(
            {("group1",)},
            {("group1", "AG01"): ["Name", "id", "Type"]},
            {("group1",), ("extra",)},
            {("group1", "AG01"): ["Name", "id"]},
        )
        kinds = {item["kind"]: item for item in issues}
        self.assertNotIn("fields_only_qgis", kinds)
        self.assertEqual(kinds["only_kmz_group"]["kmz"], "extra")
        self.assertNotIn("only_qgis", kinds)

    def test_kmz_only_field_and_order(self):
        issues = layer_path_issues(
            set(),
            {("Roads",): ["id", "name", "type"]},
            set(),
            {("Roads",): ["id", "type", "name", "extra"]},
        )
        kinds = {item["kind"]: item["detail"] for item in issues}
        self.assertEqual(kinds["fields_only_kmz"], "extra")
        self.assertIn("name", kinds["field_order"])
        self.assertNotIn("fields_only_qgis", kinds)

    def test_empty_folder_skips_fields(self):
        issues = layer_path_issues(
            set(),
            {("AG01",): ["Name", "id"]},
            set(),
            {("AG01",): None},
        )
        self.assertEqual(issues, [])

    def test_placemarks_without_fields(self):
        issues = layer_path_issues(
            set(),
            {("AG01",): ["Name", "id"]},
            set(),
            {("AG01",): []},
        )
        self.assertEqual([item["kind"] for item in issues], ["kmz_no_fields"])

    def test_missing_qgis_layer(self):
        issues = layer_path_issues(
            set(),
            {("AG01",): ["Name"]},
            set(),
            {},
        )
        self.assertEqual(issues[0]["kind"], "only_qgis")
        self.assertEqual(issues[0]["qgis"], "AG01")


if __name__ == "__main__":
    unittest.main()
