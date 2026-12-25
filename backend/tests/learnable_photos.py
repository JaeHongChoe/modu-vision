"""Photos a small model can learn on the CPU, for tests that need a training to end with a model.

``test_api_v2.png`` gives both classes one colour on purpose, so nothing can be learned from those photos. A
training whose every round gives all validation photos the same answer ends as failed (engine/training_rounds.py).
"""
import io

from PIL import Image

from backend.tests.test_api_v2 import wait

COLOURS = {"OK": (110, 130, 60), "NG": (200, 60, 50)}
# EfficientNet-B0 without a pretrained file needs one to two hundred small steps before its answers differ, depending
# on the seed and the processor.
SMALL_RECIPE = dict(model="efficientnet_b0", inputSize=128, batchSize=4, learningRate=.01, epochs=40, patience=40, seed=7)


def coloured(label, number):
    image = Image.new("RGB", (64, 64), tuple(value + number % 8 for value in COLOURS[label]))
    image.putpixel((number % 64, number // 64), (0, 0, 0))  # every photo keeps its own bytes
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def learnable_drop(per_label=16):
    """The two class folders as one upload: ``files`` and ``data`` of the import request."""
    names = [(label, number) for label in COLOURS for number in range(per_label)]
    return ([("files", (f"{label}-{number}.png", coloured(label, number), "image/png")) for label, number in names],
            {"relativePaths": [f"data/{label}/{label}-{number}.png" for label, number in names]})


def imported_learnable(api, project, *, per_label=16):
    files, data = learnable_drop(per_label)
    response = api.post(f"/api/v2/projects/{project}/imports", files=files, data=data)
    assert response.status_code == 202, response.text
    assert wait(api, project, response.json()["id"])["state"] == "done"
