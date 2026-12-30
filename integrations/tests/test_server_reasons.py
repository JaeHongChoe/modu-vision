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
    def assigned(path):
        return {node.targets[0].id: node.value for node in ast.parse((ROOT / path).read_text(encoding="utf-8")).body
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}

    locks = assigned("backend/release_gate.py")   # the codes of the two locks stand there: release_gate.LINE_CODE
    keys = [key for key in assigned("backend/api/v2/decision_reasons.py")["MESSAGES"].keys if key is not None]
    codes = [key.value if isinstance(key, ast.Constant) else locks[key.attr].value for key in keys]
    return sorted({*codes, "model_deleted", "model_not_ready", "line_model_mode"} - {"OK", "NG"})


def test_every_recheck_the_server_answers_is_result_3_with_error_0(tmp_path):
    """The model's own recheck, a pass that is held and a busy server look the same to the controller."""
    codes = server_reasons()
    assert {"inference_busy", "timeout", "low_confidence", "line_pass_not_released", "unreadable", "line_not_offered"} <= set(codes)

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
