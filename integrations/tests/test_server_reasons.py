"""The result and error words the controller gets when the server answers a recheck, or refuses the request."""
import ast
import asyncio
from pathlib import Path

import pytest

from linesim import Line

ROOT = Path(__file__).resolve().parents[2]


def server_reasons():
    """Every reason code the server has a sentence for, except its two verdicts, and the codes of refusals that the
    line route turns into a recheck. Read as text: a line PC does not carry the server's packages."""
    tree = ast.parse((ROOT / "backend/api/v2/decision_reasons.py").read_text(encoding="utf-8"))
    codes = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "MESSAGES":
            codes = [key.value for key in node.value.keys if key is not None]
    return sorted({*codes, "model_deleted", "model_not_ready", "line_model_mode"} - {"OK", "NG"})


def test_every_recheck_the_server_answers_is_result_3_with_error_0(tmp_path):
    """The model's own recheck, a pass that is held and a busy server look the same to the controller."""
    codes = server_reasons()
    assert {"inference_busy", "timeout", "low_confidence", "line_pass_not_released", "unreadable"} <= set(codes)

    async def run():
        async with Line("modbus-client", tmp_path) as line:
            await line.warm()
            for seq, code in enumerate(codes, 1):
                line.stub.recheck = code
                entry = await line.ladder.cycle(seq)
                assert entry["output"] == "recheck", line.story(entry)
                assert entry["words"][:3] + entry["words"][4:5] == [seq, 0, 3, 0], code + line.story(entry)
                assert any(entry["words"][5:]), code + line.story(entry)   # the server's decision, to look it up
    asyncio.run(run())


@pytest.mark.parametrize("status", [401, 404, 409, 413, 422, 429, 500, 503])
def test_a_request_the_server_refuses_is_result_3_with_error_4(status, tmp_path):
    async def run():
        async with Line("modbus-client", tmp_path) as line:
            await line.warm()
            line.stub.status = status
            entry = await line.ladder.cycle(1)
            assert entry["words"][:3] + entry["words"][4:5] == [1, 0, 3, 4], line.story(entry)
    asyncio.run(run())
