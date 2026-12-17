"""Keep local training receipts and exporter traces out of portable copies."""

import hashlib
import mmap


# The complete, immutable binding is for server-side audit. It includes the
# local version directory and per-photo eligibility, paths and review history.
_DIGESTS = ("dataset_fingerprint", "manifest_sha256", "split_sha256", "team_data_sha256")
_TRACE = "pkg.torch.onnx.stack_trace"


def portable_metadata(meta):
    if "training_provenance" not in meta:
        return meta
    binding = meta.get("training_provenance")
    receipts = binding if isinstance(binding, dict) else {}
    return dict(meta, training_provenance={k: receipts[k] for k in _DIGESTS if k in receipts})


def _drop_traces(graph):
    """Leave tensor data, names, licensing information and executable nodes intact."""
    for node in graph.node:
        for index in range(len(node.metadata_props) - 1, -1, -1):
            if node.metadata_props[index].key == _TRACE:
                del node.metadata_props[index]
        for attr in node.attribute:
            if attr.HasField("g"):
                _drop_traces(attr.g)
            for branch in attr.graphs:
                _drop_traces(branch)


def write_graph(archive, path, name):
    """Return the new digest when the exported copy needed a metadata edit."""
    if path.stat().st_size:
        # Avoid loading large graphs into the Python heap unless a trace is present.
        with path.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
            if data.find(_TRACE.encode()) >= 0:
                import onnx

                model = onnx.load_model(path, load_external_data=False)
                _drop_traces(model.graph)
                for function in model.functions:
                    _drop_traces(function)
                encoded = model.SerializeToString()
                archive.writestr(name, encoded)
                return hashlib.sha256(encoded).hexdigest()
    archive.write(path, name)
    return None
