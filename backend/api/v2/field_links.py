"""Which bundles of photos belong together, stored once (R696).

A photo that looks like, or has the bytes or the number of, photos of earlier bundles ties those bundles: they are one unit of
evidence (``field_evidence.unified_bundles``). Until 2026-12-30 each record carried the names of all bundles it matched, so
on a line with uniform parts the records grew with the number of photos before them.

``field_bundle_links`` is a forest: a bundle has at most one row, which names the bundle it was put under, and the one
without a row stands for its whole group. A new bundle of a group is one row, and so is the joining of two groups. No row is
ever changed or removed, and no record is written again. A record names its bundle, its group as it was then
(``bundleGroup``, where that is another bundle) and at most ``NAMED`` of the bundles it matched.

The bundles of a record of an earlier version are read as they are: they are tied by the names in the records themselves.
Such a bundle gets its one row when a new photo matches it."""
import hashlib

NAMED = 4   # bundles that one record names beside its own; ``linkedBundleCount`` says how many it matched if there were more


def schema(db):
    db.execute("""create table if not exists mes.field_bundle_links(seq integer primary key, name blob not null unique,
        bundle text not null, parent text not null)""")


def name_of(bundle):
    """A bundle as the count names it (``field_tally``)."""
    return hashlib.blake2b(f"b{bundle}".encode("utf-8", "surrogatepass"), digest_size=12).digest()


def named(assignment):
    """The bundles that this assignment itself says are one, its own first."""
    found = (assignment.get("bundle"), *(assignment.get("linkedBundles") or ()), assignment.get("bundleGroup"))
    return list(dict.fromkeys(bundle for bundle in found if bundle))


def kept(db):
    """A ledger of an earlier version that is only looked at has no such table: its records say everything."""
    return bool(db.execute("select 1 from mes.sqlite_master where type='table' and name='field_bundle_links'").fetchone())


def above(db, name):
    """The bundles this one was put under, up to the one that stands for its group, as the count names them."""
    found, seen = [], {name}
    while (row := db.execute("select parent from mes.field_bundle_links where name=?", (name,)).fetchone()):
        name = name_of(row[0])
        if name in seen:   # no version writes a circle; a damaged table must not hold up the count
            break
        seen.add(name)
        found.append((name, row[0]))
    return found


def names_above(db, names, known=None):
    """``names`` of a record and of everything its bundles were put under. ``known``: answers of one reading, kept by the
    caller: a record of an earlier version can have thousands of names, and the next one the same."""
    known = {} if known is None else known
    for own in names:
        if own not in known:
            known[own] = tuple(name for name, _ in above(db, own))
    return tuple(dict.fromkeys((*names, *(name for own in names for name in known[own]))))


def group(db, bundle, known=None):
    """The bundle that stands for the group of this one. ``known``: answers of one reading, kept by the caller."""
    if known is not None and bundle in known:
        return known[bundle]
    higher = above(db, name_of(bundle))
    root = higher[-1][1] if higher else bundle
    if known is not None:
        known[bundle] = root
    return root


def groups(db, assignment, known=None):
    """The groups that the bundles of this assignment belong to now."""
    return list(dict.fromkeys(group(db, bundle, known) for bundle in named(assignment)))


def join(db, bundle, others, *, new):
    """From now on ``bundle`` and ``others`` are one group. Returns the bundle that stands for it, and those that got a row.
    ``new``: nothing was ever put under ``bundle``."""
    known = {}
    roots = {one: group(db, one, known) for one in (bundle, *others)}
    under = {root for one, root in roots.items() if root != one}
    # A group stays the one it was, a lone bundle goes under it. Names are random, so by the smallest of two groups the way
    # up stays short: about the logarithm of the number of groups that were ever joined.
    root = min(under or {root for one, root in roots.items() if not (new and one == bundle)} or {bundle})
    put = sorted(set(roots.values()) - {root})
    db.executemany("insert into mes.field_bundle_links(name,bundle,parent) values(?,?,?)",
                   ((name_of(one), one, root) for one in put))
    return root, put


def last(db):
    return db.execute("select coalesce(max(seq),0) from mes.field_bundle_links").fetchone()[0] if kept(db) else 0


def since(db, after=0, size=5000):
    """``(number, bundle, the one it was put under)`` in the order they were stored. No reading is held open between two
    pages."""
    if not kept(db):
        return
    while page := db.execute("""select seq,bundle,parent from mes.field_bundle_links where seq>?
                                order by seq limit ?""", (after, size)).fetchall():
        yield from page
        after = page[-1][0]


def pairs(db):
    return ((bundle, parent) for _, bundle, parent in since(db))
