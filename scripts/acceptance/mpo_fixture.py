"""Build an MPO with explicit MP types, using only synthetic images."""

from io import BytesIO
from struct import pack_into, unpack_from

from PIL import Image


def camera_file(primary, *types):
    """Pillow encodes appended images as Undefined, even when resized from the original."""
    stream = BytesIO()
    previews = [primary.resize((primary.width // (i+2), primary.height // (i+2))) for i in range(len(types))]
    primary.save(stream, format="MPO", save_all=True, append_images=previews)
    data = bytearray(stream.getvalue())
    base = data.index(b"MPF\0") + 4
    assert data[base:base+4] == b"II*\0"
    index = base + unpack_from("<I", data, base + 4)[0]
    for i in range(unpack_from("<H", data, index)[0]):
        tag, _, count, offset = unpack_from("<HHII", data, index + 2 + 12*i)
        if tag == 0xB002:
            assert count == 16 * (len(types) + 1)
            for n, kind in enumerate(types, 1):
                pack_into("<I", data, base + offset + 16*n, kind)
            break
    else:
        raise AssertionError("Missing MP Entry index")
    with Image.open(BytesIO(data)) as photo:
        assert photo.format == "MPO" and photo.n_frames == 1 + len(types)
        for entry, kind in zip(photo.mpinfo[0xB002][1:], types, strict=True):
            if kind in (0x010001, 0x010002):
                expected = "VGA" if kind == 0x010001 else "Full HD"
                assert entry["Attribute"]["MPType"] == f"Large Thumbnail ({expected} Equivalent)"
    return bytes(data)
