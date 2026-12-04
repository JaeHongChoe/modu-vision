"""Size new PatchCore banks for fitting and single-photo CPU serving on this host."""

from pathlib import Path


def available_host_bytes(available, proc=Path("/proc/self/cgroup"), mounts=Path("/sys/fs/cgroup")):
    if not proc.is_file():
        return available
    for line in proc.read_text(encoding="utf-8").splitlines():
        _, controllers, relative = line.split(":", 2)
        if not controllers:
            root, limit, usage = mounts, "memory.max", "memory.current"
        elif "memory" in controllers.split(","):
            root, limit, usage = mounts / "memory", "memory.limit_in_bytes", "memory.usage_in_bytes"
        else:
            continue
        # A container may see only its own cgroup as the mount root.
        group = root / relative.strip("/")
        if not group.is_relative_to(root) or ".." in group.parts:
            group = root
        while True:
            try:
                cap = (group / limit).read_text(encoding="utf-8").strip()
                if cap != "max":
                    used = int((group / usage).read_text(encoding="utf-8"))
                    available = min(available, max(0, int(cap) - used))
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                return 0
            if group == root:
                break
            group = group.parent
    return available


def feature_budget(recipe, device_free, host_free):
    gpu = recipe["device"].startswith("cuda")
    bank = max(128, min(4096 if gpu else 1024, len(recipe["paths"]) * 16, device_free // (4 * 1024**2)))
    eligible = (
        gpu
        and recipe["inputMode"] == "whole"
        and recipe["tileSize"] == 512
        and recipe["backbone"].split(".")[0] == "wide_resnet50_2"
    )
    # Keep the previous GPU sizing margin and allow room for the larger coreset.
    # CPU serving peaked near 1 GiB total for a single candle photo at the larger budget.
    enough = device_free >= max(6 * 1024**3, bank * 4 * 1024**2 + 1024**3) and host_free >= 2 * 1024**3
    scale = 2 if eligible and enough and recipe.get("advanced", {}).get("featureBudget", 2) == 2 else 1
    return dict(
        bankLimit=bank * scale,
        samplesPerView=(256 if gpu else 64) * scale,
        candidateLimit=min(16384, 4 * bank) * scale,
        featureBudget=scale,
    )
