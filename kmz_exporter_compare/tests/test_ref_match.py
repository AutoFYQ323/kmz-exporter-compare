# -*- coding: utf-8 -*-
import pathlib
import sys
import unittest
import xml.etree.ElementTree as ET  # nosec B405

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from kmz_exporter_compare.ref_profile import (  # noqa: E402
    auto_match_fields,
    auto_match_layer,
    auto_match_layers,
    reference_summary_state,
)


def _refs(*names):
    return [{"name": name, "path": name.split("/"), "geom": "点"} for name in names]


def _pick(name, refs, fuzzy):
    info = {"name": name, "path": [name], "geom": "点"}
    ref = auto_match_layer(info, refs, fuzzy=fuzzy)
    return (ref or {}).get("name")


def _fields(*names):
    return [{"name": name, "display": name} for name in names]


def _pairs(specs):
    return [(s["ref"], s["source"]) for s in specs if s["ref"]]


def _balloon(text):
    style = ET.fromstring("<BalloonStyle><text>{}</text></BalloonStyle>".format(text))  # nosec B314
    return style


class LayerMatchTests(unittest.TestCase):
    def test_same_name_matches_without_fuzzy(self):
        self.assertEqual(_pick("NAME", _refs("NAME"), False), "NAME")
        self.assertEqual(_pick("name", _refs("NAME"), False), "NAME")

    def test_contained_name_needs_fuzzy(self):
        refs = _refs("我的文件-NAME")
        self.assertIsNone(_pick("NAME", refs, False))
        self.assertEqual(_pick("NAME", refs, True), "我的文件-NAME")

    def test_fuzzy_ignores_separators_and_case(self):
        self.assertEqual(_pick("POI_点", _refs("我的文件-POI点"), True), "我的文件-POI点")
        self.assertEqual(_pick("HUB", _refs("原图层/HUB"), True), "原图层/HUB")

    def test_unrelated_name_is_not_matched(self):
        self.assertIsNone(_pick("学校", _refs("我的文件-NAME"), True))

    def test_tie_is_left_to_the_user(self):
        self.assertIsNone(_pick("NAME", _refs("我的文件-NAME", "他的文件-NAME"), True))

    def test_tie_is_broken_by_geometry_type(self):
        refs = _refs("我的文件-NAME", "他的文件-NAME")
        refs[1]["geom"] = "面"
        self.assertEqual(_pick("NAME", refs, True), "我的文件-NAME")

    def test_exact_name_wins_over_fuzzy_candidates(self):
        refs = _refs("他的文件-NAME", "NAME")
        self.assertEqual(_pick("NAME", refs, True), "NAME")

    def test_line_layer_only_matches_line_reference(self):
        refs = _refs("道路")
        refs[0]["geom"] = "面"
        info = {"name": "道路", "path": ["道路"], "geom": "线"}
        self.assertIsNone(auto_match_layer(info, refs, fuzzy=True))
        refs[0]["geom"] = "线"
        self.assertEqual((auto_match_layer(info, refs, fuzzy=True) or {}).get("name"), "道路")

    def test_mixed_or_unknown_geometry_matches_any_type(self):
        refs = _refs("道路")
        refs[0]["geom"] = "混合"
        info = {"name": "道路", "path": ["道路"], "geom": "面"}
        self.assertIsNotNone(auto_match_layer(info, refs, fuzzy=True))


class LayerAssignTests(unittest.TestCase):
    def test_each_reference_layer_is_used_once(self):
        refs = _refs("道路", "主干道")
        units = [
            {"key": "a", "name": "主干道", "path": ["主干道"], "geom": "点"},
            {"key": "b", "name": "道路", "path": ["道路"], "geom": "点"},
        ]
        out = auto_match_layers(units, refs, fuzzy=True)
        self.assertEqual(out["a"]["name"], "主干道")
        self.assertEqual(out["b"]["name"], "道路")

    def test_best_pair_is_matched_first(self):
        # 道路 fits 主干道 only loosely, so it must not take it from the exact name.
        refs = _refs("主干道")
        units = [
            {"key": "weak", "name": "主干", "path": ["主干"], "geom": "点"},
            {"key": "exact", "name": "主干道", "path": ["主干道"], "geom": "点"},
        ]
        out = auto_match_layers(units, refs, fuzzy=True)
        self.assertEqual(sorted(out), ["exact"])

    def test_other_geometry_is_never_taken(self):
        refs = _refs("道路")
        refs[0]["geom"] = "线"
        units = [{"key": "a", "name": "道路", "path": ["道路"], "geom": "点"}]
        self.assertEqual(auto_match_layers(units, refs, fuzzy=True), {})


class FieldMatchTests(unittest.TestCase):
    def test_reference_fields_come_first_and_extras_are_off(self):
        ref_fields = [{"name": "ADDR", "display": "地址"}, {"name": "GRADE", "display": "GRADE"}]
        specs = auto_match_fields(["NAME", "ADDR"], ref_fields)
        self.assertEqual(
            [(s["ref"], s["source"], s["export"], s["display"]) for s in specs[:2]],
            [("ADDR", "ADDR", "ADDR", "地址"), ("GRADE", "", "GRADE", "GRADE")],
        )
        self.assertTrue(specs[1]["missing"])
        self.assertEqual([(s["source"], s["on"]) for s in specs[2:]], [("NAME", False)])

    def test_same_meaning_in_another_language(self):
        specs = auto_match_fields(["名称", "编码", "类型"], _fields("NAME", "CODE", "TYPE"))
        self.assertEqual(_pairs(specs), [("NAME", "名称"), ("CODE", "编码"), ("TYPE", "类型")])

    def test_abbreviated_name(self):
        specs = auto_match_fields(["起点名"], _fields("起点名称"))
        self.assertEqual(_pairs(specs), [("起点名称", "起点名")])

    def test_opposite_fields_are_not_confused(self):
        specs = auto_match_fields(["起点名称"], _fields("终点名称"))
        self.assertEqual(_pairs(specs), [("终点名称", "")])
        specs = auto_match_fields(["主干道"], _fields("次干道"))
        self.assertEqual(_pairs(specs), [("次干道", "")])

    def test_shared_generic_word_is_not_enough(self):
        specs = auto_match_fields(["road_type"], _fields("bridge_type"))
        self.assertEqual(_pairs(specs), [("bridge_type", "")])
        specs = auto_match_fields(["start_name"], _fields("end_name"))
        self.assertEqual(_pairs(specs), [("end_name", "")])

    def test_display_name_can_be_matched_too(self):
        specs = auto_match_fields(["地址"], [{"name": "ADDR", "display": "地址"}])
        self.assertEqual(_pairs(specs), [("ADDR", "地址")])

    def test_ambiguous_choice_is_left_to_the_user(self):
        specs = auto_match_fields(["起点名称", "终点名称"], _fields("名称"))
        self.assertEqual(_pairs(specs), [("名称", "")])

    def test_each_qgis_field_is_used_once(self):
        specs = auto_match_fields(["NAME", "ROAD"], [{"name": "ROAD", "display": "NAME"}])
        self.assertEqual(_pairs(specs), [("ROAD", "ROAD")])


class ReferenceSummaryTests(unittest.TestCase):
    def test_engine_helpers_are_bound_on_demand(self):
        # engine.py needs QGIS; a stub stands in for it so the binding itself is checked.
        import sys
        import types

        import kmz_exporter_compare.ref_profile as profile

        stub = types.ModuleType("kmz_exporter_compare.engine")
        for name in profile._ENGINE_NAMES:
            setattr(stub, name, lambda *args, **kwargs: None)
        sys.modules["kmz_exporter_compare.engine"] = stub
        try:
            profile._need_qgis()
            self.assertIs(profile._kmz_get_kml_root, stub._kmz_get_kml_root)
            with self.assertRaises(ValueError):
                profile.load_reference("")
        finally:
            sys.modules.pop("kmz_exporter_compare.engine", None)

    def test_google_earth_table_when_there_is_no_description(self):
        has_summary, template = reference_summary_state(["", ""], None)
        self.assertTrue(has_summary)
        self.assertEqual(template, "")

    def test_table_in_description_is_a_summary(self):
        has_summary, _template = reference_summary_state(["<table><tr><td>a</td></tr></table>"], None)
        self.assertTrue(has_summary)

    def test_custom_text_without_placeholders(self):
        has_summary, template = reference_summary_state(["<p>备注</p>"], _balloon("$[description]"))
        self.assertFalse(has_summary)
        self.assertEqual(template, "")

    def test_balloon_without_description_shows_no_summary(self):
        has_summary, _template = reference_summary_state(["<table></table>"], _balloon("$[name]"))
        self.assertFalse(has_summary)

    def test_template_description_is_kept(self):
        has_summary, template = reference_summary_state(["<p>$[NAME]</p>"], _balloon("$[description]"))
        self.assertFalse(has_summary)
        self.assertEqual(template, "<p>$[NAME]</p>")


if __name__ == "__main__":
    unittest.main()
