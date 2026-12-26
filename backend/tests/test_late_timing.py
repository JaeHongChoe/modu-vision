from backend.api.v2 import model_timing


def test_the_next_write_removes_an_interrupted_timing_file(tmp_path):
    stale = tmp_path / ".timing.json-abc12345.tmp"
    other = tmp_path / ".something-abc12345.tmp"
    stale.write_text("{")
    other.write_text("keep")
    model_timing._write(tmp_path, {"model": "one"})
    assert not stale.exists()
    assert other.read_text() == "keep"
    assert (tmp_path / model_timing.FILE).exists()
