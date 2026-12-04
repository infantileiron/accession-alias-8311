import re
import unicodedata


TOKEN = re.compile(r"[^\W_]+", flags=re.UNICODE)
ACCESSION = re.compile(r"ac[\s-]*([0-9]{3,})")
STATUSES = {"available", "image_only", "restricted"}


def words(text):
    return TOKEN.findall(unicodedata.normalize("NFKC", text).casefold())


def compact(text):
    return " ".join(words(text))


def accession_id(text):
    match = ACCESSION.fullmatch(unicodedata.normalize("NFKC", text).casefold().strip())
    return f"AC-{match.group(1)}" if match else None


def query_fields(query):
    """Validate and normalize the query fields shared by live search and preview."""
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
    return text, mode, origin, limit


def validate_policy(policy):
    revision, dictionary = policy.get("revision"), policy.get("aliases")
    if not isinstance(revision, str) or not revision.strip() or len(revision) > 50:
        raise ValueError("revision must have between 1 and 50 characters")
    if not isinstance(dictionary, dict) or not 1 <= len(dictionary) <= 500:
        raise ValueError("aliases must be a nonempty mapping of at most 500 rules")
    lookup = {}
    for alias, targets in dictionary.items():
        if (not isinstance(alias, str) or not 1 <= len(words(alias)) <= 8
                or len(alias) > 120 or accession_id(alias)):
            raise ValueError("invalid alias phrase")
        normalized = tuple(words(alias))
        if normalized in lookup:
            raise ValueError("alias normalization collision")
        if (not isinstance(targets, list) or not 1 <= len(targets) <= 6
                or any(not isinstance(target, str) or not compact(target) or len(target) > 120 for target in targets)):
            raise ValueError("invalid canonical name list")
        options = tuple(sorted({compact(target) for target in targets}))
        if len(options) != len(targets):
            raise ValueError("duplicate canonical names")
        lookup[normalized] = options
    if any(tuple(words(target)) in lookup for options in lookup.values() for target in options):
        raise ValueError("canonical name may not be another alias")
    checks = policy.get("checks")
    if not isinstance(checks, list) or not 2 <= len(checks) <= 80:
        raise ValueError("dictionary requires 2–80 release checks")
    seen_text = set()
    for check in checks:
        if not isinstance(check, dict) or set(check) - {"text", "origin", "mode", "expected_id"}:
            raise ValueError("release checks need a query and expected_id")
        text = check.get("text")
        if not isinstance(text, str) or not compact(text) or "expected_id" not in check:
            raise ValueError("release check text and expected_id are required")
        expected = check["expected_id"]
        if expected is not None and (not isinstance(expected, str) or accession_id(expected) != expected):
            raise ValueError("expected_id must be a normalized accession or null")
        identity = (compact(text), check.get("origin"), check.get("mode"))
        if any(value is not None and not isinstance(value, str) for value in identity):
            raise ValueError("release check filters must be strings")
        if identity in seen_text:
            raise ValueError("duplicate release check")
        seen_text.add(identity)
    return lookup


def rewrite(tokens, lookup):
    matches, remaining = [], []
    longest = max(map(len, lookup))
    position = 0
    while position < len(tokens):
        matched = ()
        for size in range(min(longest, len(tokens) - position), 0, -1):
            phrase = tuple(tokens[position:position + size])
            if phrase in lookup:
                matched = phrase
                break
        if matched:
            matches.append({"alias": " ".join(matched), "alternatives": list(lookup[matched])})
            position += len(matched)
        else:
            remaining.append(tokens[position])
            position += 1
    return matches, remaining
