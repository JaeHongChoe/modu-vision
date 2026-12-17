from unittest import TestCase

from research.small_defect.release import select, select_multires


def result(small, missed, alarms, seconds=0.25):
    return {
        "counts": {
            "defect": 30, "flagged_defect": 30 - missed,
            "empty": 20, "passed_empty": 20 - alarms,
        },
        "area": [[small, 40]],
        "seconds_p50": seconds,
    }


class SelectionTests(TestCase):
    def test_prefers_improvement_in_more_paired_cells(self):
        base = [result(10, 2, 4), result(10, 3, 4)]
        a = [result(11, 2, 12), result(11, 3, 12)]
        b = [result(30, 0, 0), result(30, 4, 0)]
        self.assertEqual(select(base, {"B": a, "D": b}), "B")

    def test_prefers_fewer_misses_when_improvements_repeat_equally(self):
        base = [result(10, 2, 4)]
        self.assertEqual(select(base, {"B": [result(40, 2, 1)], "D": [result(11, 1, 20)]}), "D")

    def test_requires_small_box_gain_without_more_misses(self):
        self.assertIsNone(select([result(10, 2, 4)], {"D": [result(10, 0, 0)]}))


class MultiresSelectionTests(TestCase):
    def test_prefers_preserving_large_hits_to_greater_small_gain(self):
        base = result(10, 1, 5)
        base["area"].append([25, 35])
        m = result(11, 1, 10)
        m["area"].append([25, 35])
        t = result(20, 0, 0)
        t["area"].append([24, 35])
        self.assertEqual(select_multires([base], {"M": [m], "T": [t]}), "M")

    def test_ranks_candidates_even_without_a_successful_cell(self):
        base = result(10, 0, 5)
        m = result(10, 1, 5)
        t = result(9, 0, 5)
        self.assertEqual(select_multires([base], {"M": [m], "T": [t]}), "T")
