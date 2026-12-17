"""Regression checks for coordinate clipping, paired counts, and the trainable adapter."""
import json

import torch
from torch import nn

from .data import area_results
from .model import AdaptQV, loss
from .oracle import reachable


def test_area_and_paired_hits_use_same_one_to_one_class_matching(tmp_path):
    truth = [[0, 0, 128, 128, 0], [0, 0, 100, 100, 1]]
    pred = [[0, 0, 128, 128, 0, .9], [0, 0, 128, 128, 0, .8],
            [0, 0, 100, 100, 1, .6]]
    path = tmp_path / 'hits.json'
    result = area_results([(pred, truth), ([], [])], .7, path)
    assert result['area'] == [[0, 1], [1, 1], [0, 0], [0, 0]]
    assert result['counts']['false_boxes'] == result['counts']['passed_empty'] == 1
    assert json.loads(path.read_text(encoding='utf-8')) == [[0], []]


def test_tile_oracle_compares_with_full_box():
    assert reachable([90, 0, 130, 10], (80, 0, 180, 100), 1, 1)
    assert not reachable([90, 0, 130, 10], (0, 0, 100, 100), 1, 1)


def test_adapter_starts_at_frozen_projection_and_updates_only_qv():
    original = nn.Linear(16, 48, bias=False).requires_grad_(False)
    adapter = AdaptQV(original)
    inputs = torch.randn(2, 4, 16)
    expected = original(inputs)
    torch.testing.assert_close(adapter(inputs), expected)
    opt = torch.optim.SGD(adapter.parameters(), lr=.1)
    adapter(inputs).sum().backward()
    opt.step()
    q, k, v = adapter(inputs).chunk(3, -1)
    a, b, c = expected.chunk(3, -1)
    torch.testing.assert_close(b, k)
    assert not torch.equal(q, a) and not torch.equal(v, c)


def test_focal_loss_handles_positive_and_empty_photos():
    points = torch.tensor([[8., 8.]])
    stride = torch.tensor([8])
    scores = torch.zeros(2, 1, 2, requires_grad=True)
    centers = torch.zeros(2, 1, 1, requires_grad=True)
    distances = torch.full((2, 1, 4), 4., requires_grad=True)
    targets = [torch.tensor([[0., 0., 16., 16., 1.]]), torch.empty(0, 5)]
    loss(((scores, centers, distances), points, stride), targets).backward()
    assert scores.grad[0, 0, 1] < 0 and (scores.grad[1] > 0).all()
    assert (distances.grad[0] != 0).any() and (distances.grad[1] == 0).all()
