import torch
from timm.models.eva import Eva

from pretrain.models import tokens
from pretrain.objectives import gram_anchor


def test_gram_preserves_pairwise_cosines_and_detaches_reference():
    x = torch.tensor([[[1., 0.], [0., 1.], [1., 1.]]], requires_grad=True)
    assert gram_anchor(x.flip(-1), x).item() == 0
    y = x.detach().clone().requires_grad_()
    loss = gram_anchor(y, x.roll(1, dims=1))
    loss.backward()
    assert loss.item() > 0 and y.grad.abs().sum() > 0 and x.grad is None


def test_rotary_tokens_match_native_and_support_masked_checkpointing():
    net = Eva(img_size=64, patch_size=16, embed_dim=64, depth=2, num_heads=4,
              num_classes=0, num_reg_tokens=4, use_rot_pos_emb=True, dynamic_img_size=True)
    image = torch.randn(2, 3, 64, 80)
    native = net.forward_features(image)
    cls, patches = tokens(net, image)
    torch.testing.assert_close(cls, native[:, 0])
    torch.testing.assert_close(patches, native[:, 5:])
    net.set_grad_checkpointing(True)
    mask = torch.zeros(2, 20, dtype=torch.bool)
    mask[:, 0] = True
    replacement = torch.zeros(64, requires_grad=True)
    _, masked = tokens(net, image, mask, replacement)
    masked[:, 0, 0].sum().backward()
    assert replacement.grad.abs().sum() > 0


import json

import pytest
import timm

from pretrain import evaluate, export, models, train
from test_train import assert_same, final_state, run


@pytest.mark.parametrize("arm", ["A0", "A1", "A2", "A3"])
def test_structure_resume_and_export(arm, smoke_config, synthetic, tmp_path):
    cfg = json.loads(open(smoke_config).read())
    cfg["model"].update(arch="vit_large_patch16_dinov3.lvd1689m", arm=arm, drop_path=0,
                        overrides=dict(embed_dim=64, depth=2, num_heads=4, img_size=64))
    cfg["crops"].update(global_size=64, local_size=32, mode="capped_tile")
    cfg["objective"]["gram_weight"] = 1.
    config = tmp_path / "config.json"
    config.write_text(json.dumps(cfg))
    torch.manual_seed(7)
    plain = models.build_backbone({**cfg["model"], "arm": "A0"}).eval()
    torch.manual_seed(7)
    adapted = models.build_backbone(cfg["model"]).eval()
    x = torch.randn(1, 3, 64, 64)
    torch.testing.assert_close(adapted.forward_features(x), plain.forward_features(x), atol=0, rtol=0)
    full = tmp_path / "full"
    split = tmp_path / "split"
    assert run(str(config), synthetic, full, "train.max_steps=3") == 0
    assert run(str(config), synthetic, split, "train.max_steps=1") == 0
    assert run(str(config), synthetic, split, "train.max_steps=3") == 0
    for key in ("student", "teacher", "optimizer", "dino", "ibot"):
        assert_same(final_state(full)[key], final_state(split)[key])
    meta = export.export(split, tmp_path / "out")
    path = tmp_path / "out" / "backbone.safetensors"
    loaded = timm.create_model(meta["arch"], pretrained=True, pretrained_cfg_overlay={"file": str(path)},
                               num_classes=0, dynamic_img_size=True, **meta["overrides"]).eval()
    reference, _ = evaluate.load_backbone(f"ckpt:{train.checkpoints(split)[-1]}", cfg["model"], "cpu")
    torch.testing.assert_close(loaded.forward_features(x), reference.forward_features(x), atol=0, rtol=0)
