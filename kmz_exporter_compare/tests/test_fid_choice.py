# -*- coding: utf-8 -*-
import unittest

from kmz_exporter_compare.fid_choice import (
    FidSelection,
    apply_fid_columns,
    fid_field_name,
    ref_display_path,
)


class FidSelectionTests(unittest.TestCase):
    def test_default_exports_nothing(self):
        choice = FidSelection()
        self.assertEqual(choice.summary(["a", "b"]), (2, 0))
        self.assertFalse(choice.exports("a"))

    def test_switch_on_starts_at_zero_and_allows_ticks(self):
        choice = FidSelection()
        choice.set_layer("a", True)
        self.assertFalse(choice.exports("a"))
        choice.set_enabled(True)
        choice.set_layer("a", True)
        self.assertEqual(choice.summary(["a", "b"]), (2, 1))

    def test_switching_again_clears_ticks(self):
        choice = FidSelection(True, ["a", "b"])
        choice.set_enabled(False)
        choice.set_enabled(True)
        self.assertEqual(choice.summary(["a", "b"]), (2, 0))

    def test_only_a_field_named_fid_counts(self):
        self.assertEqual(fid_field_name(["Name", "FID"]), "FID")
        self.assertEqual(fid_field_name(["fid"]), "fid")
        self.assertEqual(fid_field_name(["ogc_fid", "Name"]), "")

    def test_existing_fid_field_is_kept_or_dropped(self):
        columns = [("Name", "Name"), ("FID", "FID")]
        self.assertEqual(apply_fid_columns(columns, "FID", False, "field"), [("Name", "Name")])
        self.assertEqual(
            apply_fid_columns([("Name", "Name")], "FID", True, "field"),
            [("Name", "Name"), ("FID", "FID")],
        )
        self.assertEqual(
            apply_fid_columns(columns, "FID", True, "field"),
            [("Name", "Name"), ("FID", "FID")],
        )

    def test_layers_without_the_field_do_not_gain_a_synthetic_id(self):
        columns = [("Name", "Name")]
        self.assertEqual(apply_fid_columns(columns, "", True, "field"), columns)
        self.assertEqual(apply_fid_columns(columns, "", True, "id"), [("Name", "Name"), ("__fid__", "FID")])
        self.assertEqual(
            apply_fid_columns([("Name", "Name"), ("FID", "FID")], "", True, "id"),
            [("Name", "Name"), ("FID", "FID")],
        )

    def test_path_puts_the_layer_name_first(self):
        self.assertEqual(ref_display_path(("A", "B")), "B / A")
        self.assertEqual(ref_display_path(("A", "B", "C")), "C / B / A")
        self.assertEqual(ref_display_path((), "B"), "B")


if __name__ == "__main__":
    unittest.main()
