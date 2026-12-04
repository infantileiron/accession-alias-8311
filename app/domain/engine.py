from .text_rules import STATUSES, accession_id, compact, rewrite, validate_policy, words


def _name_options(records, origin, mode):
    return [row for row in records if row.get("status") in STATUSES
            and (not origin or compact(row["origin"]) == origin)
            and (mode != "room" or row["status"] == "available")
            and (mode != "scan" or row["status"] != "restricted")]


def _to_item(row, score, matches):
    return {"id": row["id"], "taxon": row["taxon"], "origin": row["origin"],
            "shelf": row["shelf"], "access": row["status"],
            "handoff": {"available": "pull_specimen", "image_only": "send_public_scan",
                        "restricted": "obtain_curator_consent"}[row["status"]],
            "score": score, "matched": matches}


def evaluate(query, records, policy, context):
    text = query.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 240 or not words(text):
        raise ValueError("text must contain 1–240 characters of accession or name terms")
    mode = query.get("mode", "any")
    if mode not in ("any", "scan", "room"):
        raise ValueError("mode must be any, scan, or room")
    origin = query.get("origin", "")
    if not isinstance(origin, str) or len(origin) > 60:
        raise ValueError("origin must be a short string")
    limit = query.get("limit", 8)
    if type(limit) is not int or not 1 <= limit <= 25:
        raise ValueError("limit must be a 1–25 integer")
    indexed = _name_options(records, compact(origin), mode)
    lookup = validate_policy(policy)
    metadata = {"dictionary": policy["revision"], "rewrites": [], "warnings": []}
    exact = accession_id(text)
    if exact:
        matched = [_to_item(row, 100, [exact]) for row in indexed if row["id"] == exact]
        metadata["path"] = "accession"
        return {"items": matched, "metadata": metadata}
    hits, stray = rewrite(words(text), lookup)
    metadata["rewrites"] = hits
    guesses = []
    for match in hits:
        alternatives = {name for name in match["alternatives"]
                        if any(compact(row["taxon"]) == name for row in indexed)}
        if len(alternatives) > 1:
            metadata["warnings"].append("ambiguous_alias")
            metadata["ask"] = sorted(alternatives)
            return {"items": [], "metadata": metadata}
        if not alternatives:
            return {"items": [], "metadata": metadata}
        guesses.append(next(iter(alternatives)))
    ranked = []
    for row in indexed:
        taxon = compact(row["taxon"])
        if any(guess != taxon for guess in guesses):
            continue
        searchable = words(" ".join([row["taxon"], *row["common"], *row["tags"], row["origin"]]))
        if any(term not in searchable for term in stray):
            continue
        score = 40 * len(guesses) + 2 * sum(term in words(row["taxon"]) for term in stray) + len(stray)
        if not guesses and compact(text) == taxon:
            score += 25
        ranked.append(_to_item(row, score, guesses + stray))
    ranked.sort(key=lambda row: (-row["score"], row["id"]))
    return {"items": ranked[:limit], "metadata": metadata}
