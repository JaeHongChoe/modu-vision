from unittest import TestCase

from research.small_defect.paired import compare


class PairedTests(TestCase):
    def test_counts_each_transition_on_identical_photos_and_boxes(self):
        base = [
            [1, True, [True, True, False, False], [True] * 4],
            [2, False, [False, True], [False, False]],
            [3, True, [], []],
            [4, False, [], []],
        ]
        candidate = [
            [1, False, [True, False, True, False], [True] * 4],
            [2, True, [True, True], [False, False]],
            [3, False, [], []],
            [4, True, [], []],
        ]
        self.assertEqual(compare(base, candidate), {
            "small_hit": [1, 1, 1, 1],
            "large_hit": [1, 0, 1, 0],
            "defect_miss": [0, 1, 1, 0],
            "empty_alarm": [0, 1, 1, 0],
        })


    def test_rejects_truncated_or_changed_fold(self):
        row = [1, True, [True], [True]]
        with self.assertRaises(ValueError):
            compare([row], [])
        with self.assertRaises(ValueError):
            compare([row], [[2, True, [True], [True]]])
        with self.assertRaises(ValueError):
            compare([row], [[1, True, [True], [False]]])
