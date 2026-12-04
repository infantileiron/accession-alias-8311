from app.errors import Conflict, Missing
from app.inventory import change_number, rows_at_head, snapshot_digest
from app.jsoncodec import digest, dump, integer, load
from app.policies import get
from app.postings import build, catalog_for


def active(db):
    row = db.execute("SELECT releases.* FROM releases JOIN live USING(generation)").fetchone()
    return dict(row) if row else None


def require_generation(db, expected):
    integer(expected, "expected_generation")
    current = active(db)
    observed = current["generation"] if current else 0
    if observed != expected:
        raise Conflict("Publication changed", details={"generation": observed})
    return current


def get_release(db, generation):
    integer(generation, "generation", 1)
    row = db.execute("SELECT * FROM releases WHERE generation=?", (generation,)).fetchone()
    if row is None:
        raise Missing("Release does not exist")
    return dict(row)


def all_releases(db):
    return [dict(row) for row in db.execute("SELECT * FROM releases ORDER BY generation DESC LIMIT 100")]


def materialized(db, generation):
    return [(row["document_id"], row["sequence"], load(row["body"])) for row in db.execute(
        "SELECT * FROM release_documents WHERE generation=? ORDER BY document_id", (generation,))]


def snapshot_rows(db, release, document_ids):
    """Fetch only the requested documents from a published release.

    Search resolves a candidate set through the index and then loads just those rows,
    so growing the catalog does not force every query to walk the whole snapshot.
    """
    ids = sorted(set(document_ids))
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    return [(row["document_id"], row["sequence"], load(row["body"])) for row in db.execute(
        f"SELECT document_id,sequence,body FROM release_documents "
        f"WHERE generation=? AND document_id IN ({placeholders}) ORDER BY document_id",
        (release["generation"], *ids))]


def ensure_indexes(db):
    """Backfill indexes for releases that predate the catalog-keyed store.

    Called at startup. A current database resolves every generation, so this is a
    couple of queries; a migrated database is repaired once here instead of every
    search falling back to a full scan.
    """
    known = {row[0] for row in db.execute("SELECT generation FROM release_index")}
    for release in db.execute("SELECT generation,parent FROM releases ORDER BY generation"):
        generation = release["generation"]
        if generation in known:
            continue
        documents = materialized(db, generation)
        catalog = digest([[key, sequence, body] for key, sequence, body in documents])
        parent = release["parent"]
        parent_catalog = catalog_for(db, parent) if parent is not None else None
        build(db, catalog, parent, parent_catalog, generation, documents)
        db.execute("INSERT INTO release_index VALUES (?,?)", (generation, catalog))
        known.add(generation)


def checked_snapshot(db, release):
    rows = materialized(db, release["generation"])
    if snapshot_digest(rows) != release["checksum"]:
        raise Conflict("Published snapshot does not match its checksum")
    return rows


def publish(db, revision, expected, actor, reason="publish", target=None):
    previous = require_generation(db, expected)
    get(db, revision)
    if target is None:
        records = rows_at_head(db)
    else:
        template = checked_snapshot(db, get_release(db, target))
        current_by_id = {key: (seq, body) for key, seq, body in rows_at_head(db)}
        # A new value, ACL or withdrawal supersedes the historical value even during rollback.
        records = [(key, *current_by_id[key]) for key, _, _ in template if key in current_by_id]
    signature = snapshot_digest(records)
    high_water = change_number(db)
    if previous and reason == "publish" and all(
        previous[key] == value for key, value in
        (("checksum", signature), ("revision", revision), ("high_water", high_water))
    ):
        return previous
    # The index depends only on catalog contents, never on the dictionary.
    catalog = digest([[key, sequence, body] for key, sequence, body in records])
    previous_catalog = catalog_for(db, previous["generation"]) if previous else None
    generation = db.execute(
        "INSERT INTO releases(revision,parent,high_water,checksum,reason,actor) VALUES (?,?,?,?,?,?)",
        (revision, previous["generation"] if previous else None, high_water, signature, reason, actor)
    ).lastrowid
    db.executemany("INSERT INTO release_documents VALUES (?,?,?,?)",
                   [(generation, key, sequence, dump(body)) for key, sequence, body in records])
    build(db, catalog, previous["generation"] if previous else None, previous_catalog, generation, records)
    db.execute("INSERT INTO release_index VALUES (?,?)", (generation, catalog))
    db.execute("INSERT INTO live VALUES (1,?) ON CONFLICT(singleton) DO UPDATE SET generation=excluded.generation",
               (generation,))
    return get_release(db, generation)
