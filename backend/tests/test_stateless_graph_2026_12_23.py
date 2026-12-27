"""Ruling P4-1 of 2026-12-23: a session is kept for many photos only where the construction of the model shows that no
answer depends on the photos before."""
from types import SimpleNamespace

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import model_binding, session_reuse
from backend.engine import model_files, stateless_graph
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_acceleration import url
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_model_binding_2026_12_22 import operating, trained  # noqa: F401

# Every operator of the graphs the product's own training has exported so far: 81 different files of the classifiers
# (with their map graphs), detectors, oriented detectors, segmenters, tile models and photo enhancement on the
# development server, operator sets 17, 18 and 20, standard domain only, without functions.
EXPORTED = """Add ArgMax AveragePool BatchNormalization Cast Clip Concat Constant ConstantOfShape Conv Div Equal Erf Exp
Expand Flatten Gather Gelu Gemm GlobalAveragePool InstanceNormalization LayerNormalization MatMul MaxPool Mul ReduceMax
ReduceMean ReduceMin Relu Reshape Resize ScatterElements Shape Sigmoid Slice Softmax Split Sqrt Squeeze Sub Transpose
Unsqueeze Where""".split()


def value(name):
    return helper.make_tensor_value_info(name, TensorProto.FLOAT, None)


def model(*nodes, opset=17, domains=(), functions=(), initializers=()):
    graph = helper.make_graph(list(nodes), "g", [value("x")], [value("y")], list(initializers))
    imports = [helper.make_opsetid("", opset), *(helper.make_opsetid(name, 1) for name in domains)]
    return helper.make_model(graph, opset_imports=imports, functions=list(functions), ir_version=9).SerializeToString()


def body(op, **attributes):
    return helper.make_graph([helper.make_node(op, ["x"], ["b"], **attributes)], "body", [], [value("b")])


def branch(op):
    condition = numpy_helper.from_array(np.array(True), "condition")
    return model(helper.make_node("If", ["condition"], ["y"], then_branch=body("Relu"), else_branch=body(op)),
                 initializers=[condition])


def loop(op):
    inner = helper.make_graph(
        [helper.make_node("Identity", ["go"], ["on"]), helper.make_node(op, ["carried"], ["next"])], "body",
        [helper.make_tensor_value_info("i", TensorProto.INT64, []),
         helper.make_tensor_value_info("go", TensorProto.BOOL, []),
         value("carried")], [helper.make_tensor_value_info("on", TensorProto.BOOL, []), value("next")])
    times = numpy_helper.from_array(np.array(2, np.int64), "times")
    return model(helper.make_node("Loop", ["times", "", "x"], ["y"], body=inner), initializers=[times])


def dropout(training):
    switch = numpy_helper.from_array(np.array(training), "training")
    return model(helper.make_node("Dropout", ["x", "", "training"], ["y"]), initializers=[switch])


def local_function(domain, op):
    function = helper.make_function(domain, op, ["a"], ["b"], [helper.make_node("Relu", ["a"], ["b"])],
                                    [helper.make_opsetid("", 17)])
    return model(helper.make_node(op, ["x"], ["y"], domain=domain), domains=[domain], functions=[function])


NORMALIZE = ["x", "scale", "bias", "mean", "variance"]


@pytest.mark.parametrize("graph, refused", [
    (model(helper.make_node("RandomUniformLike", ["x"], ["y"], seed=1.)), ["RandomUniformLike"]),
    (model(helper.make_node("Bernoulli", ["x"], ["y"])), ["Bernoulli"]),
    (model(helper.make_node("Multinomial", ["x"], ["y"])), ["Multinomial"]),
    (branch("RandomNormalLike"), ["RandomNormalLike"]),
    (loop("RandomUniformLike"), ["RandomUniformLike"]),
    (dropout(True), ["Dropout"]),
    (dropout(False), ["Dropout"]),  # the switch is an input of the node: it is not followed
    (model(helper.make_node("BatchNormalization", NORMALIZE, ["y"], training_mode=1)), ["BatchNormalization"]),
    (model(helper.make_node("BatchNormalization", NORMALIZE, ["y", "m", "v"])), ["BatchNormalization"]),
    (model(helper.make_node("Attention", ["x"], ["y"], domain="com.microsoft"), domains=["com.microsoft"]),
     ["com.microsoft.Attention"]),
    (model(helper.make_node("LSTM", ["x"], ["y"])), ["LSTM"]),  # not looked up, so not admitted
    (local_function("local", "Mine"), ["graph"]),
    (local_function("com.microsoft", "Gelu"), ["graph"]),
    (model(helper.make_node("Relu", ["x"], ["y"]), opset=9), ["graph"]),
    (model(), ["graph"]),
    (b"not a graph", ["graph"]),
], ids=lambda value: ",".join(value) if isinstance(value, list) else "graph")
def test_what_is_not_shown_stateless_is_refused(graph, refused):
    assert stateless_graph.refusals(graph) == refused


@pytest.mark.parametrize("graph", [
    branch("Sigmoid"), loop("Relu"),
    model(helper.make_node("Dropout", ["x"], ["y"])),
    model(helper.make_node("BatchNormalization", NORMALIZE, ["y"])),
    model(helper.make_node("Relu", ["x"], ["y"], domain="ai.onnx")),
])
def test_a_plain_graph_is_shown(graph):
    assert stateless_graph.refusals(graph) == []


def test_every_operator_of_the_products_own_exports_is_admitted():
    assert not set(EXPORTED) - stateless_graph.OPERATORS


def test_the_list_admits_no_operator_that_draws_random_numbers():
    drawn = {"RandomNormal", "RandomNormalLike", "RandomUniform", "RandomUniformLike", "Multinomial", "Bernoulli"}
    assert not drawn & stateless_graph.OPERATORS
    kind = getattr(onnx.defs.OpSchema, "NodeDeterminism", None)
    for name in stateless_graph.OPERATORS:
        schema = onnx.defs.get_schema(name)  # a name the standard does not know would admit nothing, unnoticed
        # The standard calls these non-deterministic because a body or a third input may be, and Range because its
        # description uses Loop. Bodies are walked, the third input of Dropout refuses the node, a Range is arithmetic.
        if kind is not None and hasattr(schema, "node_determinism") and name not in ("Dropout", "If", "Loop", "Range"):
            assert schema.node_determinism != kind.NonDeterministic, name


def test_every_graph_of_the_folder_and_the_engine_count(tmp_path):
    root = tmp_path / "m"
    write_model(root)
    (root / "classifier.onnx").write_bytes(model(helper.make_node("Relu", ["x"], ["y"])))
    runtime = Classifier(root)
    assert stateless_graph.shown(runtime, model_files.read(root)) == (True, [])
    assert stateless_graph.shown(SimpleNamespace(), model_files.read(root)) == (False, ["engine"])
    (root / "enhancement.onnx").write_bytes(model(helper.make_node("Bernoulli", ["x"], ["y"])))
    assert stateless_graph.shown(runtime, model_files.read(root)) == (False, ["Bernoulli"])


def test_the_card_names_the_operator_and_a_proof_needs_the_present_rule(server, operating, monkeypatch):
    _, api = server
    project, model_id, root = operating
    digest = model_binding.load(project, model_id).digest
    assert session_reuse.check(project, model_id) and session_reuse.proven(project, model_id, digest)
    monkeypatch.setattr(stateless_graph, "RULE", stateless_graph.RULE + 1)
    assert not session_reuse.proven(project, model_id, digest)
    assert session_reuse.state(project, model_id)["state"] == "unchecked"
    # The same photos agree again, but the graph is not shown any more.
    monkeypatch.setattr(stateless_graph, "OPERATORS", stateless_graph.OPERATORS - {"MatMul"})
    assert session_reuse.check(project, model_id) is False and not session_reuse.proven(project, model_id, digest)
    card = api.get(url(project["id"], model_id)).json()["sessionReuse"]
    assert (card["state"], card["refused"], card["photos"], card["differing"]) == ("not_shown", ["MatMul"], 4, 0)
