"""Report paired aggregate counts without releasing photo or box identifiers."""


def compare(base, candidate):
    # both, baseline only, candidate only, neither
    result = {key: [0] * 4 for key in ("small_hit", "large_hit", "defect_miss", "empty_alarm")}
    indices = {(True, True): 0, (True, False): 1, (False, True): 2, (False, False): 3}
    for a, b in zip(base, candidate, strict=True):
        id_a, alarm_a, hits_a, small_a = a
        id_b, alarm_b, hits_b, small_b = b
        if id_a != id_b or small_a != small_b:
            raise ValueError("Cannot pair different photos or annotations")
        for hit_a, hit_b, small in zip(hits_a, hits_b, small_a, strict=True):
            key = "small_hit" if small else "large_hit"
            result[key][indices[hit_a, hit_b]] += 1
        if small_a:
            result["defect_miss"][indices[not alarm_a, not alarm_b]] += 1
        else:
            result["empty_alarm"][indices[alarm_a, alarm_b]] += 1
    return result
