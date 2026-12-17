from unittest import TestCase

from PIL import Image
import torch

from research.small_defect.multires import merge, resize, resolutions


class MultiresTests(TestCase):
    def test_merge_suppresses_only_same_class_in_score_order(self):
        low = torch.tensor([[0, 0, 10, 10, 0, .6], [0, 0, 10, 10, 1, .7]])
        high = torch.tensor([[0, 0, 10, 10, 0, .8], [20, 20, 22, 22, 0, .5]])
        torch.testing.assert_close(merge(low, high), torch.cat((high[:1], low[1:], high[1:])))

    def test_merge_caps_results_after_suppression(self):
        x = torch.arange(110, dtype=torch.float32) * 4
        boxes = torch.stack((x, x, x + 2, x + 2, x * 0, x / 500), dim=1)
        torch.testing.assert_close(merge(boxes[:55], boxes[55:]), boxes.flip(0)[:100])

    def test_resize_preserves_aspect_and_scales_targets(self):
        image = Image.new("RGB", (1200, 800))
        for length, height in [(1024, 683), (1536, 1024)]:
            resized, scale = resize(image, length)
            self.assertEqual(resized.size, (length, height))
            self.assertEqual(scale * 1200, length)

    def test_resolution_stream_uses_both_values_and_repeats_for_seed(self):
        from itertools import islice

        a = list(islice(resolutions(41), 40))
        self.assertEqual(set(a), {1024, 1536})
        self.assertEqual(a, list(islice(resolutions(41), 40)))
        self.assertNotEqual(a, list(islice(resolutions(42), 40)))
