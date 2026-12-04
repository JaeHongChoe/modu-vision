"""Convert the pinned RealESRNet checkpoint inside the enhancement engine environment."""

import argparse
from pathlib import Path

from .enhancement_assets import check_weights


def export(model, path):
    import torch

    model.eval().cpu()
    torch.onnx.export(
        model, torch.zeros(1, 3, 32, 32), str(path),
        input_names=["image"], output_names=["restored"],
        dynamic_axes={"image": {2: "height", 3: "width"},
                      "restored": {2: "out_height", 3: "out_width"}},
        opset_version=17, dynamo=False,
    )


def convert(weights, output):
    from kornia.models.rrdbnet import RRDBNet
    from safetensors.torch import load_file

    check_weights(weights)
    model = RRDBNet(scale=4, num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32)
    model.load_state_dict(load_file(weights), strict=True)
    export(model, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    convert(opts.weights, opts.output)
