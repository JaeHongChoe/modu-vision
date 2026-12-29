"""What every version of the program writes into the parts of a record that tests write by hand."""

DRAWN = dict(bundle="unit", group=None, stream="unsampled", excluded=False, wouldPass=False)


def drawn(**fields):
    """A sample assignment with all that every version wrote (``field_evidence.complete``)."""
    return dict(DRAWN, **fields)
