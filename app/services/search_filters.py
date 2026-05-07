def apply_follower_filter(results: list[dict], min_fans: int | None, max_fans: int | None) -> tuple[list[dict], dict]:
    before = len(results)
    if min_fans is None and max_fans is None:
        return list(results), {"before": before, "after": before, "dropped_unknown": 0}

    filtered: list[dict] = []
    dropped_unknown = 0
    for row in results:
        follower_count = row.get("follower_count")
        if follower_count is None:
            dropped_unknown += 1
            continue
        if min_fans is not None and follower_count < min_fans:
            continue
        if max_fans is not None and follower_count > max_fans:
            continue
        filtered.append(row)

    return filtered, {"before": before, "after": len(filtered), "dropped_unknown": dropped_unknown}
