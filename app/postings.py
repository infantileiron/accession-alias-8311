from collections import Counter, defaultdict
from itertools import chain

from app.domain.text_rules import compact, words

# Structured keys are never produced by ``words`` for user text (which only yields
# letters/digits), so they cannot collide with ordinary vocabulary while still living
# in the same per-catalog index.
ID_KEY = "@id:"
TAXON_KEY = "@taxon:"
ORIGIN_KEY = "@origin:"
STATUS_KEY = "@status:"

# Free-text fields kept searchable by the lexical index.
FREE_TEXT = ("text", "title", "name", "summary", "aliases", "keywords")
STATUSES = ("available", "image_only", "restricted")


def surface(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return list(chain.from_iterable(surface(element) for element in value[:100]))
    return []


def searchable_words(record):
    """Words a stray query term may match, matching ``engine.render`` exactly."""
    parts = [record.get("taxon"), *(record.get("common") or []), *(record.get("tags") or []),
             record.get("origin")]
    return words(" ".join(part for part in parts if isinstance(part, str)))


def structured_keys(record):
    """Exact taxonomy and workflow keys stored for a record. Pure and idempotent."""
    keys = [ID_KEY + record["id"]]
    taxon = record.get("taxon")
    if isinstance(taxon, str):
        keys.append(TAXON_KEY + compact(taxon))
    origin = record.get("origin")
    if isinstance(origin, str):
        # Store the key even when it compacts to "", matching a per-record comparison.
        keys.append(ORIGIN_KEY + compact(origin))
    if record.get("status") in STATUSES:
        keys.append(STATUS_KEY + record["status"])
    return keys


def document_terms(record):
    """Everything indexed for ``record``. Shared by release builds and previews."""
    # Only searchable surface fields are indexed. ACL, workflow state and metadata remain private.
    result = Counter(token for key in sorted(set(FREE_TEXT) & record.keys())
                     for part in surface(record[key]) for token in words(part) if token.strip())
    for token in searchable_words(record):
        result[token] += 1
    # Exact keys let retrieval filter before ranking without walking every document.
    # Withdrawals and ACLs are still never indexed.
    for token in structured_keys(record):
        result[token] = 1
    return result


def build(db, catalog, previous_generation, previous_catalog, generation, rows):
    """Populate the index for ``catalog`` (the digest of the release's documents).

    A catalog digest that is already indexed needs nothing. Otherwise the postings of
    documents whose body is unchanged since the parent release are copied, and only
    new or mutated documents are tokenized. Publishing a dictionary-only change reuses
    the entire catalog index; it does not re-tokenize the catalog.
    """
    if db.execute("SELECT 1 FROM postings WHERE catalog=? LIMIT 1", (catalog,)).fetchone():
        return
    reused = set()
    if previous_generation is not None and previous_catalog is not None:
        db.execute(
            "INSERT INTO postings(catalog,term,document_id,frequency) "
            "SELECT ?,p.term,p.document_id,p.frequency FROM postings AS p "
            "JOIN release_documents AS old ON old.generation=? AND old.document_id=p.document_id "
            "JOIN release_documents AS new ON new.generation=? AND new.document_id=p.document_id "
            "WHERE p.catalog=? AND old.sequence=new.sequence AND old.body=new.body",
            (catalog, previous_generation, generation, previous_catalog),
        )
        reused = {row[0] for row in db.execute(
            "SELECT new.document_id FROM release_documents AS new "
            "JOIN release_documents AS old USING(document_id,sequence,body) "
            "WHERE new.generation=? AND old.generation=?",
            (generation, previous_generation))}
    db.executemany(
        "INSERT INTO postings(catalog,term,document_id,frequency) VALUES (?,?,?,?)",
        ((catalog, term, doc, count) for doc, _, record in rows if doc not in reused
         for term, count in document_terms(record).items()),
    )


def catalog_for(db, generation):
    row = db.execute("SELECT catalog FROM release_index WHERE generation=?", (generation,)).fetchone()
    return row[0] if row else None


def lookup(db, generation, query):
    catalog = catalog_for(db, generation)
    if catalog is None:
        return []
    vocabulary = sorted(set(words(query)))[:48]
    if not vocabulary:
        return []
    placeholders = ",".join("?" for _ in vocabulary)
    # No cap: a frequent term must not hide a document that belongs ahead of the pack.
    return [row[0] for row in db.execute(
        f"SELECT document_id FROM postings WHERE catalog=? AND term IN ({placeholders}) "
        "GROUP BY document_id ORDER BY COUNT(*) DESC, SUM(frequency) DESC, document_id",
        (catalog, *vocabulary))]


class MemoryIndex:
    """In-memory index over a supplied record list (used by previews and direct evaluation)."""

    __slots__ = ("_terms",)

    def __init__(self, mapping):
        self._terms = mapping

    def docs(self, token):
        return self._terms.get(token, frozenset())

    def union(self, tokens):
        tokens = list(tokens)
        if not tokens:
            return frozenset()
        return frozenset().union(*(self.docs(token) for token in tokens))

    @classmethod
    def from_records(cls, records):
        mapping = defaultdict(set)
        for record in records:
            for token in document_terms(record):
                mapping[token].add(record["id"])
        return cls({token: frozenset(ids) for token, ids in mapping.items()})


class PostingIndex:
    """Index backed by a catalog-keyed posting store, queried term by term.

    Retrieval asks only for the terms a query needs, so a lookup never reads the
    whole catalog or decodes a single body. The per-query caches keep the number
    of round trips proportional to the query, not the catalog size.
    """

    __slots__ = ("_db", "_catalog", "_cache", "_unions")

    def __init__(self, db, generation):
        self._db = db
        self._catalog = catalog_for(db, generation)
        self._cache = {}
        self._unions = {}

    def _indexed(self):
        if self._catalog is None:
            raise LookupError("No index is published for this generation")
        return self._catalog

    def docs(self, token):
        if token not in self._cache:
            self._cache[token] = frozenset(row[0] for row in self._db.execute(
                "SELECT document_id FROM postings WHERE catalog=? AND term=?",
                (self._indexed(), token)))
        return self._cache[token]

    def union(self, tokens):
        tokens = tuple(sorted(set(tokens)))
        if not tokens:
            return frozenset()
        if tokens not in self._unions:
            placeholders = ",".join("?" for _ in tokens)
            self._unions[tokens] = frozenset(row[0] for row in self._db.execute(
                f"SELECT DISTINCT document_id FROM postings "
                f"WHERE catalog=? AND term IN ({placeholders})",
                (self._indexed(), *tokens)))
        return self._unions[tokens]
