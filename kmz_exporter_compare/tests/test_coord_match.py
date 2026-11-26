# -*- coding: utf-8 -*-
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from coord_match import assign_one_to_one


class AssignOneToOneTests(unittest.TestCase):
    def test_added_feature_stays_unmatched(self):
        pairs = [(0.0, 0, 0), (0.0, 1, 1)]
        used_left, used_right, _links = assign_one_to_one(pairs)
        self.assertEqual(used_left, {0, 1})
        self.assertEqual(used_right, {0, 1})
        self.assertNotIn(2, used_left)

    def test_removed_feature_stays_unmatched(self):
        pairs = [(0.0, 0, 0), (0.0, 1, 1)]
        _used_left, used_right, _links = assign_one_to_one(pairs)
        self.assertNotIn(2, used_right)

    def test_move_beyond_tolerance_is_not_passed_in(self):
        pairs = [(0.0, 0, 0)]
        used_left, used_right, _links = assign_one_to_one(pairs)
        self.assertEqual(used_left, {0})
        self.assertNotIn(1, used_left)
        self.assertNotIn(1, used_right)

    def test_within_tolerance_matches_and_zero_is_exact(self):
        within = assign_one_to_one([(0.2, 0, 0)])
        exact = assign_one_to_one([(0.0, 0, 0)])
        self.assertEqual(within[0], {0})
        self.assertEqual(exact[0], {0})

    def test_negative_distance_is_not_a_match(self):
        used_left, used_right, _links = assign_one_to_one([(-1.0, 0, 0), (0.0, 1, 1)])
        self.assertEqual(used_left, {1})
        self.assertEqual(used_right, {1})
        self.assertNotIn(0, used_left)

    def test_closer_partner_is_kept(self):
        pairs = [
            (0.0, 0, 0),
            (0.05, 0, 1),
            (0.05, 1, 0),
            (0.0, 1, 1),
        ]
        used_left, used_right, links = assign_one_to_one(pairs)
        self.assertEqual(used_left, {0, 1})
        self.assertEqual(used_right, {0, 1})
        self.assertEqual(links, {0: 0, 1: 1})


if __name__ == "__main__":
    unittest.main()
