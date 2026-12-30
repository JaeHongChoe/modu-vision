"""Does the construction of a model show that no answer depends on an earlier photo?

A comparison of sample photos cannot show it: a graph may keep state that only another photo reveals. The graphs
themselves can. A graph of standard ONNX operators is a function of its inputs and its constants, unless one of the
operators draws random numbers. So every node of every graph, in every branch and loop body, has to be on the list
below, and everything else is refused: random operators, operators of other domains (their code is not described by
the ONNX standard), functions defined in the file (ONNX Runtime may run a kernel of its own under the same name) and
operator sets older than the ones whose rules are applied here. An operator that is missing from the list is refused
until somebody has looked it up.

What this cannot see: a defect in ONNX Runtime, a driver or a GPU kernel that leaves something behind between two runs;
GPU arithmetic that rounds differently from run to run, with or without a kept session; and state in the product's own
code around the graph, which is covered by naming the engine classes that were read for it (``ENGINES``).

It is a check of operator names, not of the validity of the model. It sets no upper limit for the operator set and does
not look at types, value ranges, duplicate indices of ScatterND or casts whose result the standard leaves open; such a
model may answer wrongly or differently on another machine, with a kept session and with a fresh one alike. And nothing
here guarantees that the code before and after the graph is still the one that was read: a person raises ``RULE`` when
the product's code or a library changes in a way that matters, and the environment of a proof (``session_reuse``) names
the versions of the runtime and the device, not of every library.
"""
RULE = 1  # raise it with every change of the rule: a proof made under another one does not count
OLDEST = 11  # older operator sets describe Dropout and BatchNormalization in other ways
# Deterministic, without state between runs, and free of side effects by the ONNX operator definitions.
OPERATORS = frozenset("""
Abs Acos Add And ArgMax ArgMin Asin Atan AveragePool BatchNormalization Cast CastLike Ceil Celu Clip Compress Concat
Constant ConstantOfShape Conv ConvTranspose Cos CumSum DepthToSpace DequantizeLinear Div Dropout Einsum Elu Equal Erf
Exp Expand EyeLike Flatten Floor Gather GatherElements GatherND Gelu Gemm GlobalAveragePool GlobalMaxPool Greater
GreaterOrEqual GridSample GroupNormalization HardSigmoid HardSwish Identity If InstanceNormalization IsInf IsNaN LRN
LayerNormalization LeakyRelu Less LessOrEqual Log LogSoftmax Loop LpNormalization MatMul Max MaxPool Mean Min Mish Mod
Mul Neg NonMaxSuppression NonZero Not OneHot Or PRelu Pad Pow QuantizeLinear Range Reciprocal ReduceL1 ReduceL2
ReduceLogSumExp ReduceMax ReduceMean ReduceMin ReduceProd ReduceSum ReduceSumSquare Relu Reshape Resize RoiAlign Round
ScatterElements ScatterND Selu Shape Sigmoid Sign Sin Slice Softmax Softplus Softsign SpaceToDepth Split Sqrt Squeeze
Sub Sum Tanh ThresholdedRelu Tile TopK Transpose Trilu Unique Unsqueeze Where Xor
""".split())
# Engine classes whose Python code was read for this rule: they keep the settings and the sessions, and write nothing
# during one photo that the next one reads.
ENGINES = {("backend.engine.getitune_runtime", "Classifier"), ("backend.engine.getitune_detection", "Detector"),
           ("backend.engine.segmentation_runtime", "Segmenter"), ("backend.engine.patch_runtime", "Runtime")}


def _nodes(graph):
    for node in graph.node:
        yield node
        for attribute in node.attribute:
            if attribute.HasField("g"):
                yield from _nodes(attribute.g)
            for body in attribute.graphs:
                yield from _nodes(body)


def _refused(node):
    if node.domain not in ("", "ai.onnx"):
        return f"{node.domain}.{node.op_type}"
    if node.op_type not in OPERATORS:
        return node.op_type
    if node.op_type == "Dropout" and len(node.input) > 2 and node.input[2]:
        return node.op_type  # the third input can switch the random mask on
    if node.op_type == "BatchNormalization" and (
            len(node.output) > 1 or any(a.name == "training_mode" and a.i for a in node.attribute)):
        return node.op_type  # training: it keeps running averages
    return None


def refusals(graph):
    """What stops one graph (its bytes) from being shown stateless: names of operators, or ``graph`` for the file
    itself. Empty when it is shown."""
    import onnx
    try:
        model = onnx.load_model_from_string(graph)
    except Exception:  # protobuf raises several unrelated types
        return ["graph"]
    versions = [entry.version for entry in model.opset_import if entry.domain in ("", "ai.onnx")]
    if not model.graph.node or model.functions or model.training_info or not versions or min(versions) < OLDEST:
        return ["graph"]
    return sorted({name for node in _nodes(model.graph) if (name := _refused(node))})


def shown(runtime, files):
    """``(True, [])`` when every graph of the held model and the engine that runs them are shown stateless, otherwise
    ``(False, what was not shown)``. All graphs of the folder count, also one that only draws an explanation."""
    kind = type(runtime)
    if (kind.__module__, kind.__qualname__) not in ENGINES:
        return False, ["engine"]
    graphs = files.graphs()
    found = sorted({reason for graph in graphs for reason in refusals(graph)})
    return bool(graphs) and not found, found if graphs else ["graph"]
