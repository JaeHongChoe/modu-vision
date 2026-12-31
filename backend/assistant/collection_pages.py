"""Keep collection continuations aligned with the items the assistant can actually read."""

from fastapi import HTTPException

SIZE = 100
CURSORS = {
    "inspection_results": "after", "decisions": "after", "search_decisions": "after",
    "list_photos": "cursor", "excluded_photos": "cursor",
}
OFFSETS = {
    "list_inspections", "project_models", "review_queue", "disagreements", "list_label_requests",
    "server_queue", "list_inference_keys", "list_registered_folders",
}
PROJECTS = {"list_projects", "home_summary"}


def with_offset(name, scoped):
    # Scoped project lists are filtered to at most one result before compaction.
    # Never disclose the presence or number of other projects through the continuation.
    return name in OFFSETS or name in PROJECTS and not scoped


def describe(name, schema, scoped):
    """Annotate the provider copy only. The API and download limits stay unchanged."""
    if name in CURSORS:
        instruction = f"Copy nextCursor to {CURSORS[name]} with the same filters and order until absent."
    elif with_offset(name, scoped):
        instruction = "If nextOffset is present, use it as offset to check for another page."
    else:
        return schema
    limit = schema["properties"]["limit"]
    if name != "decisions":
        limit["maximum"] = SIZE
    limit["description"] = f"At most {SIZE} items per JSON page. {instruction}"
    return schema


def number(value, minimum):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        value = int(value)
    if type(value) is not int or value < minimum:
        raise HTTPException(422, "한 번에 조회할 수량과 시작 위치를 확인하십시오.")
    return value


def bound(name, args, schema, scoped):
    if name not in CURSORS and not with_offset(name, scoped):
        return
    if "offset" in args:
        args["offset"] = number(args["offset"], 0)
    if "limit" in args:
        value = number(args["limit"], 1)
        # Photo routes enforce their ceiling in the handler instead of OpenAPI.
        if value > schema["properties"]["limit"].get("maximum", 500):
            raise HTTPException(422, "한 번에 조회할 수량을 확인하십시오.")
        args["limit"] = min(value, SIZE)


def cursor_matches(name, rows, cursor):
    key = "decisionId" if name in {"decisions", "search_decisions"} else "id"
    if any(row.get(key) is None for row in rows):
        return False
    if cursor is None:
        return True
    if not rows:
        return False
    if name in {"list_photos", "excluded_photos"}:
        if not isinstance(cursor, str) or cursor.count("~") != 1:
            return False
        cursor = cursor.split("~")[0 if name == "list_photos" else 1]
    return rows[-1][key] == cursor


def check(name, args, raw, result, scoped):
    if name not in CURSORS and not with_offset(name, scoped):
        return
    rows = raw.get("items")
    limit = args.get("limit", SIZE)
    if (not isinstance(rows, list) or not isinstance(result.get("items"), list)
            or len(result["items"]) != len(rows) or len(rows) > limit):
        raise HTTPException(502, "조회한 항목 수를 확인할 수 없습니다.")
    if name in CURSORS:
        cursor = raw.get("nextCursor")
        if ("nextCursor" not in raw or cursor != result.get("nextCursor")
                or not cursor_matches(name, result["items"], cursor)
                or cursor is not None and str(cursor) == str(args.get(CURSORS[name]))):
            raise HTTPException(502, "다음 조회를 시작할 위치를 확인할 수 없습니다.")
        return
    places = raw.get("places", len(rows)) if name == "home_summary" else len(rows)
    if type(places) is not int or not len(rows) <= places <= limit:
        raise HTTPException(502, "조회한 프로젝트 수를 확인할 수 없습니다.")
    if places > len(rows):
        # Said on a page that is not full as well: its missing rows are not an empty list.
        result["placesWithoutNumbers"] = places - len(rows)
    if places == limit:
        # A full page may be the last one. This is where to check, not a claim of more rows.
        result["nextOffset"] = args.get("offset", 0) + places
