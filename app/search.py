from app.domain.contracts import DEMOS
from app.domain.engine import plan, render
from app.errors import BusinessError, Missing
from app.jsoncodec import dump, object_value
from app.policies import get
from app.postings import MemoryIndex, PostingIndex
from app.releases import active, snapshot_rows


def context_for(actor, current, query):
    context = {"actor": actor.name, "role": actor.role,
               "revision": current["revision"], "generation": current["generation"]}
    if "minute" in query:
        context["minute"] = query["minute"]
    return context


def execute(query, rows, policy, context):
    query = object_value(query, "query")
    if sum(len(str(key)) for key in query) > 1500 or len(dump(query).encode("utf-8")) > 16000:
        raise BusinessError("Query exceeds its size limit")
    try:
        resolved = context.get("resolved")
        if resolved is None:
            resolved = plan(query, policy, context.get("index") or MemoryIndex.from_records(rows))
        result = object_value(render(rows, resolved), "result")
        items = result.get("items")
        if not isinstance(items, list) or any(not isinstance(item, dict) or
             not isinstance(item.get("id"), str) or not item["id"] for item in items):
            raise BusinessError("Invalid item list returned by search")
        dump(result)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        raise BusinessError(str(error)[:300]) from error
    return result


def live_search(db, query, actor):
    query = object_value(query, "query")
    current = active(db)
    if current is None:
        raise Missing("Publish a catalog before searching")
    policy = get(db, current["revision"])
    context = context_for(actor, current, query)
    index = PostingIndex(db, current["generation"])
    try:
        resolved = plan(query, policy, index)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        raise BusinessError(str(error)[:300]) from error
    # Load only the documents the plan can rank, instead of every published record.
    candidates = [body for _, _, body in snapshot_rows(db, current, resolved["ids"])]
    result = execute(query, candidates, policy, {**context, "index": index, "resolved": resolved})
    return {**result, "generation": current["generation"], "revision": current["revision"],
            "snapshot": current["checksum"]}


def validate_examples(rows, policy, actor, examples=None, current=None, index=None):
    current = current or {"revision": 0, "generation": 0}
    cases = examples if examples is not None else DEMOS
    if not isinstance(cases, (list, tuple)) or not 1 <= len(cases) <= 100:
        raise BusinessError("Supply 1–100 query examples")
    # Preview resolves each example through the same planner the live release uses.
    # The index runs over the draft input, and callers may pass it in so several
    # example sets over the same draft do not each rebuild it.
    index = index or MemoryIndex.from_records(rows)
    output = []
    for case in cases:
        if not isinstance(case, (list, tuple)) or len(case) != 2:
            raise BusinessError("Each example is [query, expected_top_id]")
        query, expected = case
        query = object_value(query, "example query")
        if expected is not None and not isinstance(expected, str):
            raise BusinessError("Expected item ID must be a string or null")
        result = execute(query, rows, policy, {**context_for(actor, current, query), "index": index})
        actual = result["items"][0]["id"] if result["items"] else None
        output.append({"expected": expected, "actual": actual, "pass": actual == expected})
    return {"matched": sum(row["pass"] for row in output), "total": len(output), "cases": output}
