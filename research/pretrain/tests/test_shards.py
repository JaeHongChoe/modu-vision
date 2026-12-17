import csv
import io
import json
import tarfile

from PIL import Image

from pretrain import manifest, shards


def test_round_trip_keeps_original_bytes(synthetic, tmp_path):
    root, path = synthetic
    index = shards.pack(str(path), {"*": str(root)}, str(tmp_path / "s"), shard_size=25, workers=2, log=lambda *_: None)
    rows = manifest.read_rows(path)
    assert index["complete"] and index["totals"]["ok"] == len(rows) and index["totals"]["resized"] == 0
    store = shards.ShardStore(tmp_path / "s" / "index.json")
    ids = [r["id"] for r in rows]
    location = store.locate(ids)
    for i, row in enumerate(rows):
        data = store.read(int(location["shard"][i]), int(location["offset"][i]), int(location["size"][i]))
        assert data == (root / row["path"]).read_bytes()
    # the tar files are ordinary tar archives whose members match the sidecar offsets
    sidecar = list(csv.DictReader(open(tmp_path / "s" / "shard-000000.tsv"), delimiter="\t"))
    with tarfile.open(tmp_path / "s" / "shard-000000.tar") as tar:
        for entry in sidecar:
            member = tar.getmember(entry["member"])
            assert member.offset_data == int(entry["offset"])
            assert tar.extractfile(member).read() == store.read(0, int(entry["offset"]), int(entry["size"]))
    assert shards.verify(str(tmp_path / "s" / "index.json"), log=lambda *_: None)["bad"] == []


def test_downscale_caps_shorter_side_and_records_original_size(synthetic, tmp_path):
    root, path = synthetic
    index = shards.pack(str(path), {"*": str(root)}, str(tmp_path / "d"), shard_size=60, short_side=150, quality=85,
                        workers=1, polite=False, log=lambda *_: None)
    assert index["totals"]["resized"] > 0
    for side in sorted((tmp_path / "d").glob("shard-*.tsv")):
        for entry in csv.DictReader(open(side), delimiter="\t"):
            assert min(int(entry["stored_width"]), int(entry["stored_height"])) <= 150
            if entry["resized"] == "1":
                assert min(int(entry["width"]), int(entry["height"])) > 150
    store = shards.ShardStore(tmp_path / "d" / "index.json")
    rows = manifest.read_rows(path)
    location = store.locate([r["id"] for r in rows])
    big = next(i for i in range(len(rows)) if location["stored_width"][i] != location["width"][i])
    with Image.open(io.BytesIO(store.read(int(location["shard"][big]), int(location["offset"][big]),
                                          int(location["size"][big])))) as image:
        assert image.size == (location["stored_width"][big], location["stored_height"][big])


def test_packing_resumes_and_detects_corruption(synthetic, tmp_path):
    root, path = synthetic
    out = tmp_path / "r"
    first = shards.pack(str(path), {"*": str(root)}, str(out), shard_size=40, workers=1, polite=False,
                        limit_shards=1, log=lambda *_: None)
    assert not first["complete"]
    stamp = (out / "shard-000000.tar").stat().st_mtime_ns
    second = shards.pack(str(path), {"*": str(root)}, str(out), shard_size=40, workers=2, polite=False,
                         log=lambda *_: None)
    assert second["complete"] and (out / "shard-000000.tar").stat().st_mtime_ns == stamp
    with open(out / "shard-000001.tar", "r+b") as stream:
        stream.seek(1000)
        stream.write(b"corrupt")
    assert shards.verify(str(out / "index.json"), log=lambda *_: None)["bad"] == ["shard-000001"]


def test_missing_files_are_recorded_not_fatal(synthetic, tmp_path):
    root, path = synthetic
    rows = manifest.read_rows(path)[:5]
    rows[2]["path"] = "synth-a/does-not-exist.jpg"
    manifest.write(tmp_path / "m.tsv", rows)
    index = shards.pack(str(tmp_path / "m.tsv"), {"*": str(root)}, str(tmp_path / "x"), workers=1, polite=False,
                        log=lambda *_: None)
    assert index["totals"]["missing"] == 1 and index["totals"]["ok"] == 4
    done = json.loads((tmp_path / "x" / "shard-000000.done").read_text(encoding="utf-8"))
    assert done["missing"] == 1
