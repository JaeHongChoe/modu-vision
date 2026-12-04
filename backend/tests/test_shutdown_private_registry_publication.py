from backend.engine import runtime_process_control as codec
import json
import pytest
def test_private_codec_matches_real_streaming_publication_and_retains_order(tmp_path):
    rows = [
        {'z': None, 'a': [1, False], '한글': '보존'},
        {'b': 1, 'a': 2},
        {'a': 2, 'b': 1},
        {'number': 1.25, 'nested': {'z': 1, 'a': 2}},
    ]
    emitted = []
    for index, value in enumerate(rows):
        path = tmp_path / (str(index) + '.json')
        codec.atomic_private_json(path, value)
        raw = path.read_bytes()
        emitted.append(raw)
        assert codec.private_json_bytes(value) == raw
        assert (path.stat().st_mode & 0o777) == 0o600
    assert emitted[1] != emitted[2]
    assert json.loads(emitted[1]) == json.loads(emitted[2])
    with pytest.raises(ValueError):
        codec.private_json_bytes({'value': float('nan')})
