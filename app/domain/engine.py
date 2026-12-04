from .text_rules import (accession_id, compact, query_fields, rewrite, validate_policy,
                         words)
from app.postings import ID_KEY, ORIGIN_KEY, STATUS_KEY, TAXON_KEY, MemoryIndex

_ANY_STATUSES = ("available", "image_only", "restricted")


def _allowed_statuses(mode):
    # The workflow filter is applied before ambiguity is judged, so a name that is
    # unambiguous only after filtering is not reported as ambiguous.
    if mode == "room":
        return ("available",)
    if mode == "scan":
        return ("available", "image_only")
    return _ANY_STATUSES


def _filtered(index, origin, mode):
    ids = index.union(STATUS_KEY + status for status in _allowed_statuses(mode))
    if origin is not None:
        # A supplied origin filters even if it compacts to "", so the key must exist
        # for records whose origin compacts to "" as well.
        ids = ids & index.docs(ORIGIN_KEY + origin)
    return frozenset(ids)


def _to_item(row, score, matches):
    return {"id": row["id"], "taxon": row.get("taxon", ""), "origin": row.get("origin", ""),
            "shelf": row.get("shelf", ""), "access": row["status"],
            "handoff": {"available": "pull_specimen", "image_only": "send_public_scan",
                        "restricted": "obtain_curator_consent"}[row["status"]],
            "score": score, "matched": matches}


def plan(query, policy, index):
    """Resolve a query against an index without touching every document.

    The plan mirrors ``render`` exactly: origin and mode filters are applied first,
    ambiguity is judged only among the survivors, and the candidate set contains
    every document that could satisfy the ranking gates. Callers fetch just those
    documents instead of walking the whole catalog.
    """
    text, mode, origin, limit = query_fields(query)
    lookup = validate_policy(policy)
    metadata = {"dictionary": policy["revision"], "rewrites": [], "warnings": []}
    # Match a full scan exactly: filtering keys off the *normalized* origin, so an
    # origin that normalizes to nothing (for example only whitespace) does not filter.
    base = _filtered(index, compact(origin) or None, mode)
    exact = accession_id(text)
    if exact:
        metadata["path"] = "accession"
        return {"kind": "accession", "ids": index.docs(ID_KEY + exact) & base,
                "exact": exact, "guesses": [], "stray": [], "text": text,
                "limit": limit, "metadata": metadata}
    hits, stray = rewrite(words(text), lookup)
    metadata["rewrites"] = hits
    guesses = []
    for match in hits:
        options = {name for name in match["alternatives"] if index.docs(TAXON_KEY + name) & base}
        if len(options) > 1:
            metadata["warnings"].append("ambiguous_alias")
            metadata["ask"] = sorted(options)
            return {"kind": "ambiguous", "ids": frozenset(), "exact": None, "guesses": [],
                    "stray": stray, "text": text, "limit": limit, "metadata": metadata}
        if not options:
            return {"kind": "empty", "ids": frozenset(), "exact": None, "guesses": [],
                    "stray": stray, "text": text, "limit": limit, "metadata": metadata}
        guesses.append(next(iter(options)))
    if len(set(guesses)) > 1:
        ids = frozenset()
    elif guesses:
        ids = index.docs(TAXON_KEY + guesses[0]) & base
    else:
        ids = base
    if stray:
        # Requiring every stray term is one batched lookup rather than one per term.
        ids = ids & index.union(stray)
    return {"kind": "ranked", "ids": frozenset(ids), "exact": None, "guesses": guesses,
            "stray": stray, "text": text, "limit": limit, "metadata": metadata}


def render(records, resolved):
    """Rank candidate records. ``records`` may be a prefiltered subset or the full set."""
    metadata = resolved["metadata"]
    ids = resolved["ids"]
    if resolved["kind"] in ("ambiguous", "empty"):
        return {"items": [], "metadata": metadata}
    if resolved["kind"] == "accession":
        exact = resolved["exact"]
        matched = [_to_item(row, 100, [exact]) for row in records
                   if row["id"] == exact and row["id"] in ids]
        return {"items": matched, "metadata": metadata}
    text, guesses, stray, limit = (resolved["text"], resolved["guesses"],
                                   resolved["stray"], resolved["limit"])
    ranked = []
    for row in records:
        if row["id"] not in ids:
            continue
        if not isinstance(row.get("taxon"), str):
            # A record without a taxonomic name can never satisfy a name query.
            continue
        taxon = compact(row["taxon"])
        if any(guess != taxon for guess in guesses):
            continue
        searchable = words(" ".join([row["taxon"], *(row.get("common") or []),
                                     *(row.get("tags") or []), str(row.get("origin", ""))]))
        if any(term not in searchable for term in stray):
            continue
        score = 40 * len(guesses) + 2 * sum(term in words(row["taxon"]) for term in stray) + len(stray)
        if not guesses and compact(text) == taxon:
            score += 25
        ranked.append(_to_item(row, score, guesses + stray))
    ranked.sort(key=lambda row: (-row["score"], row["id"]))
    return {"items": ranked[:limit], "metadata": metadata}


def evaluate(query, records, policy, context):
    index = (context or {}).get("index")
    if index is None:
        index = MemoryIndex.from_records(records)
    return render(records, plan(query, policy, index))
