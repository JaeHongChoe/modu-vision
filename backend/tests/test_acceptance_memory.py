"""Acceptance review: a classification decision leaves no model behind in memory.

Every folder inspection photo and every line request of a classification model built the model from its checkpoint
and drew a Grad-CAM heat map. The heat map's hooks kept the model and its autograd graph alive through a reference
cycle that passes through PyTorch's C++ graph, which the garbage collector cannot free: on the development server
one 24-photo folder inspection grew the listener by about 2 GB and each line request by about 85 MB, until the
process was killed. These checks hold a weak reference to every model a decision builds and require it to be gone
after the decision.
"""
import gc
import weakref

import numpy as np
import torch


def test_classification_decisions_keep_no_model_alive(tmp_path, monkeypatch):
    from backend.engine import trainer
    from backend.engine.classification.model import create_classification_model

    built = []

    def recording(*args, **kwargs):
        model = create_classification_model(*args, **kwargs)
        built.append(weakref.ref(model))
        return model

    model = create_classification_model(backbone="resnet18", num_classes=2, pretrained=False)
    checkpoint = tmp_path / "best_model.pt"
    torch.save({"model_state_dict": model.state_dict(), "classes": ["OK", "NG"], "image_size": [32, 32],
                "backbone": "resnet18"}, checkpoint)
    del model
    monkeypatch.setattr(trainer, "create_classification_model", recording)
    photo = (np.random.default_rng(3).random((40, 40, 3)) * 255).astype(np.uint8)
    for _ in range(3):
        result = trainer.infer("classification", checkpoint, photo, device="cpu")
        assert result.predictions["predicted_class"] in ("OK", "NG")
    gc.collect()
    assert len(built) == 3
    assert [ref() for ref in built] == [None, None, None], "a decision left its model in memory"
