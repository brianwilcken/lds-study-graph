"""Publish a local verification receipt only after the policy scenarios and source checks pass."""
from datetime import date
from hashlib import sha256
import json
import subprocess
import sys

from scraper.study_ui import audit, retrieval
from scraper.study_ui.provenance import registry, evidence

HOME = registry.HOME
RECEIPT = HOME / "verified.json"
TEST = HOME.parents[2] / "tests/test_authority.py"


def digest(roster):
    files = [HOME / name for name in ("registry.py", "policy.py", "evidence.py", "verify.py", "api.py")]
    files += [HOME.parent / "synthesis_model.py", HOME.parents[1] / "source_history.py"]
    return audit.version([registry.fingerprint(roster), *[sha256(f.read_bytes()).hexdigest() for f in files]])


def enabled(roster):
    try:
        receipt = json.loads(RECEIPT.read_text())
        date.fromisoformat(receipt["date"])
        return (receipt["digest"] == digest(roster) and receipt["version"] == roster["version"]
                and receipt["sources"] == len(roster["statements"]) > 0 and bool(receipt["checks"])
                and (not TEST.is_file() or receipt["checks"] == sha256(TEST.read_bytes()).hexdigest()))
    except (OSError, KeyError, ValueError):
        return False


def validate(roster, fetch=evidence.lookup):
    queue = registry.validate(roster)
    ids = {r["id"] for r in roster["statements"]}
    if len(ids) != len(roster["statements"]) or not ids:
        raise ValueError("Expected uniquely identified statements")
    if not roster["terms"] or not roster["people"] or not roster["sources"]:
        raise ValueError("Missing leadership records")
    for row in roster["statements"]:
        if (row["review"] != "verified" or not row["method"] or row["collection"] not in retrieval.COLLECTIONS
                or retrieval.is_import(row["collection"]) or not row["locator"].startswith("https://")):
            raise ValueError("Only reviewed, located public records may be published")
        if row.get("original") and not row["original"].startswith("https://"):
            raise ValueError("Missing original record locator")
        if row.get("person") and row["person"] not in roster["people"]:
            raise ValueError("Unknown person")
        for k in ("date", "recorded", "publication"):
            if row.get(k):
                registry.bounds(row[k])
        links = [l["target"] for l in row.get("links", [])] + row.get("covers", [])
        links += [row[k] for k in ("qualification", "authorization") if row.get(k)]
        if set(links) - ids:
            raise ValueError("A statement refers to an unknown source")
        if row.get("official_publication") and not row.get("edition"):
            raise ValueError("Missing verified edition")
        fetch(row)
    return queue


def main():
    roster = registry.release()
    candidate = digest(roster)
    checks = sha256(TEST.read_bytes()).hexdigest()
    print("Review queue", validate(roster), flush=True)
    subprocess.run([sys.executable, "-m", "pytest", "-q", str(TEST)], check=True, cwd=TEST.parent.parent)
    if candidate != digest(registry.release()) or checks != sha256(TEST.read_bytes()).hexdigest():
        raise ValueError("Release changed during checks")
    receipt = {"digest": candidate, "checks": checks, "date": date.today().isoformat(),
               "sources": len(roster["statements"]), "version": roster["version"]}
    temp = RECEIPT.with_suffix(".tmp")
    temp.write_text(json.dumps(receipt, indent=2) + "\n")
    temp.replace(RECEIPT)


if __name__ == "__main__":
    main()
