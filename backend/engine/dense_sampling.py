"""Frequency-weighted photo sampling for controlled dense detection experiments."""

from torch.utils.data import WeightedRandomSampler


class RarePhotoSampler(WeightedRandomSampler):
    def __init__(self, dataset):
        classes = dataset.get_idx_list_per_classes()
        counts = [0] * len(dataset)
        for indices in classes.values():
            unique = set(indices)
            for i in unique:
                counts[i] = min(counts[i] or len(unique), len(unique))
        good_count = counts.count(0)
        weights = [(n or good_count) ** -0.5 for n in counts]
        super().__init__(weights, len(dataset), replacement=True)
