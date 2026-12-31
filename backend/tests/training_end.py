"""What a test says when a training did not end as trained. No product import: a small test file can use it alone."""


def told(view):
    """The code and the message of a job that ended, as its own ``GET`` answer gives them to the person who started it.
    A search has an answer for each candidate as well."""
    rows = [("job", view), *((f"candidate {number}", row) for number, row in enumerate(view.get("candidates") or [], 1))]
    lines = []
    for name, row in rows:
        failure = row.get("failure") or {}
        code, message = failure.get("code") or row.get("code"), row.get("error") or failure.get("detail")
        lines.append(f"{name} {row.get('state')}: {code}: {message}")
    return " | ".join(" ".join(line.split()) for line in lines)


def require_done(view):
    """In the words of the job and not as the whole answer: pytest shortens a dictionary before its error (Q77)."""
    state = view["state"]
    assert state == "done", told(view)
