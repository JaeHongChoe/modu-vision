"""Header checks shared with the standalone prediction package, before any pixel conversion."""


def camera_previews(image):
    """Only MPF large-thumbnail entries are secondary representations of the first photo."""
    if image.format != "MPO":
        return False
    info = getattr(image, "mpinfo", None)
    entries = info.get(0xB002) if isinstance(info, dict) else None
    if not isinstance(entries, list) or len(entries) < 2 or len(entries) != image.n_frames:
        return False
    # Pillow translates MPType 0x010001 and 0x010002 into these two values.
    # A smaller second view, an undefined entry or a mixed file is not enough.
    for entry in entries[1:]:
        attr = entry.get("Attribute") if isinstance(entry, dict) else None
        if not isinstance(attr, dict) or attr.get("MPType") not in (
            "Large Thumbnail (VGA Equivalent)", "Large Thumbnail (Full HD Equivalent)",
        ):
            return False
    return True


def representation_error(image):
    # Pillow records whether another TIFF directory exists while opening the first.
    # Avoid walking all directories in a many-page file just to reject its second page.
    if getattr(image, "is_animated", False) or (
        not hasattr(image, "is_animated") and getattr(image, "n_frames", 1) > 1
    ):
        if not camera_previews(image):
            return "multiple_frames"
        if image.tell():
            image.seek(0)
    if image.mode in ("I", "F") or image.mode.startswith("I;"):
        return "unsupported_depth"
    # A 16-bit color TIFF or PNG can already be called RGB before load() discards low bits.
    if image.format == "TIFF":
        depths = image.tag_v2.get(258, (1,))
        if any(depth > 8 for depth in (depths if isinstance(depths, tuple) else (depths,))):
            return "unsupported_depth"
    if image.format == "PNG" and any(";16" in str(tile[3]) for tile in image.tile):
        return "unsupported_depth"
    return None
