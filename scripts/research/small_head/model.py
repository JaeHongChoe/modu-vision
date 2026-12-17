"""Research-only ViTDet-style pyramid and anchor-free detector on local DINOv3 weights."""
import math

import timm
import torch
from safetensors.torch import load_file
from torch import nn
from torch.nn import functional as F
from torchvision.ops import batched_nms, generalized_box_iou_loss, sigmoid_focal_loss


class AdaptQV(nn.Module):
    def __init__(self, linear):
        super().__init__()
        self.linear = linear
        self.down = nn.ModuleList(nn.Linear(linear.in_features, 8, bias=False) for _ in range(2))
        self.up = nn.ModuleList(nn.Linear(8, linear.out_features // 3, bias=False) for _ in range(2))
        for layer in self.up:
            nn.init.zeros_(layer.weight)

    def forward(self, x):
        q, k, v = self.linear(x).chunk(3, -1)
        return torch.cat((q + self.up[0](self.down[0](x)), k, v + self.up[1](self.down[1](x))), -1)


def backbone(size, weights, adapt):
    net = timm.create_model(f'vit_{size}_patch16_dinov3', pretrained=False, num_classes=0)
    net.load_state_dict(load_file(str(weights)), strict=True)
    net.requires_grad_(False).eval()
    if adapt:
        for block in net.blocks[-4:]:
            block.attn.qkv = AdaptQV(block.attn.qkv)
    return net.cuda()


def features(net, batch):
    tokens = net.forward_features(batch)[:, net.num_prefix_tokens:]
    return tokens.transpose(1, 2).reshape(len(batch), net.embed_dim, batch.shape[-2] // 16, batch.shape[-1] // 16)


def tower():
    layers = []
    for _ in range(2):
        layers += [nn.Conv2d(96, 96, 3, padding=1), nn.GroupNorm(12, 96), nn.ReLU()]
    return nn.Sequential(*layers)


class Head(nn.Module):
    def __init__(self, channels, classes):
        super().__init__()
        self.classes = classes
        self.project = nn.Conv2d(channels, 96, 1)
        self.levels = nn.ModuleList([nn.ConvTranspose2d(96, 96, 2, 2), nn.Identity(), nn.MaxPool2d(2)])
        self.smooth = nn.ModuleList(nn.Conv2d(96, 96, 3, padding=1) for _ in self.levels)
        self.classify = tower()
        self.localize = tower()
        self.logits = nn.Conv2d(96, classes, 3, padding=1)
        self.offsets = nn.Conv2d(96, 4, 3, padding=1)
        self.centers = nn.Conv2d(96, 1, 3, padding=1)
        nn.init.constant_(self.logits.bias, math.log(.01 / .99))

    def forward(self, feature):
        feature = self.project(feature)
        outputs, points, strides = [], [], []
        for stride, scale, smooth in zip((8, 16, 32), self.levels, self.smooth):
            level = smooth(scale(feature))
            spatial = self.localize(level)
            h, w = level.shape[-2:]
            y, x = torch.meshgrid(torch.arange(h, device=level.device), torch.arange(w, device=level.device), indexing='ij')
            points.append((torch.stack([x, y], -1).flatten(0, 1) + .5) * stride)
            strides.append(torch.full((h*w,), stride, device=level.device))
            outputs.append(torch.cat([self.logits(self.classify(level)), self.centers(spatial),
                                      F.softplus(self.offsets(spatial).float()) * stride], 1).flatten(2).transpose(1, 2))
        output = torch.cat(outputs, 1).float()
        return output.split([self.classes, 1, 4], -1), torch.cat(points), torch.cat(strides)


def decode(points, distances):
    return torch.cat([points - distances[..., :2], points + distances[..., 2:]], -1)


def loss(model_output, targets):
    (scores, centers, reg), xy, stride = model_output
    classification = torch.zeros_like(scores)
    loc_loss = reg.sum() * 0
    center_loss = centers.sum() * 0
    positives = 0
    for idx, boxes in enumerate(targets):
        if not len(boxes):
            continue
        coords = boxes[:, :4]
        distances = torch.cat([xy[:, None] - coords[:, :2], coords[:, 2:] - xy[:, None]], -1)
        radius = (xy[:, None] - (coords[:, :2] + coords[:, 2:]) / 2).abs().amax(-1)
        longest = distances.amax(-1)
        valid = (distances.amin(-1) > 0) & (radius <= stride[:, None]*1.5)
        valid &= ((stride[:, None] == 8) | (longest > stride[:, None]*4))
        valid &= ((stride[:, None] == 32) | (longest <= stride[:, None]*8))
        area = (coords[:, 2:] - coords[:, :2]).prod(-1)
        smallest, assignment = area.expand_as(valid).masked_fill(~valid, torch.inf).min(1)
        keep = smallest.isfinite()
        if not keep.any():
            continue
        chosen = assignment[keep]
        classification[idx, keep, boxes[chosen, 4].long()] = 1
        pos = distances[keep, chosen]
        centerness = (pos[:, :2].minimum(pos[:, 2:]) / pos[:, :2].maximum(pos[:, 2:])).prod(1).sqrt()
        loc_loss += generalized_box_iou_loss(decode(xy[keep], reg[idx, keep]), coords[chosen], reduction='sum')
        center_loss += F.binary_cross_entropy_with_logits(centers[idx, keep, 0], centerness, reduction='sum')
        positives += len(chosen)
    return (sigmoid_focal_loss(scores, classification, reduction='sum') + loc_loss + center_loss) / max(1, positives)


def proposals(model_output, width, height):
    (scores, center, distances), xy, _ = model_output
    results = []
    for cls, ctr, reg in zip(scores, center, distances):
        joint = (cls.sigmoid() * ctr.sigmoid()).sqrt()
        score, position = joint.flatten().topk(min(1000, joint.numel()))
        point = position // cls.shape[-1]
        label = position % cls.shape[-1]
        box = decode(xy[point], reg[point])
        box[:, ::2].clamp_(0, width)
        box[:, 1::2].clamp_(0, height)
        valid = (box[:, 2:] > box[:, :2]).all(1)
        box, score, label = box[valid], score[valid], label[valid]
        keep = batched_nms(box, score, label, .5)[:100]
        results.append(torch.cat([box[keep], label[keep, None], score[keep, None]], 1))
    return results
