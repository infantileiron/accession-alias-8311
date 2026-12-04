import hashlib
import json

from .engine import evaluate
from .text_rules import STATUSES, compact, validate_policy


def preview(draft, records, context):
    validate_policy(draft)
    available_names = {compact(row["taxon"]) for row in records if row.get("status") in STATUSES}
    unknown = sorted({compact(target) for names in draft["aliases"].values() for target in names} - available_names)
    checks = []
    for example in draft["checks"]:
        request = {key: value for key, value in example.items() if key != "expected_id"}
        results = evaluate(request, records, draft, context)
        top = results["items"][0]["id"] if results["items"] else None
        checks.append({"text": request["text"], "expected_id": example["expected_id"], "actual_id": top,
                       "passed": top == example["expected_id"]})
    envelope = {"draft": draft, "catalog": sorted(records, key=lambda row: row["id"])}
    payload = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"revision": draft["revision"], "unknown_targets": unknown, "checks": checks,
            "passed": not unknown and all(check["passed"] for check in checks),
            "proof": hashlib.sha256(payload).hexdigest()}


def apply(command, payload, records, policy, context):
    if command == "set_access":
        status = payload.get("status")
        if status not in STATUSES:
            raise ValueError("invalid access status")
        current = next((row for row in records if row["id"] == payload.get("id")), None)
        if current is None:
            raise ValueError("unknown accession")
        return {"changes": [{**current, "status": status}],
                "response": {"id": current["id"], "before": current["status"], "after": status}}
    if command not in ("preview_dictionary", "publish_dictionary"):
        raise ValueError("unknown dictionary command")
    draft = payload.get("dictionary")
    if not isinstance(draft, dict):
        raise ValueError("a dictionary draft is required")
    if draft.get("revision") == policy.get("revision"):
        raise ValueError("draft must have a new revision")
    verification = preview(draft, records, context)
    if command == "preview_dictionary":
        return {"response": verification}
    if not verification["passed"] or payload.get("proof") != verification["proof"]:
        raise ValueError("current exact draft and catalog must pass preview before publish")
    return {"policy": draft, "response": verification}
