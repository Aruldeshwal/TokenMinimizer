"""Idempotent demo decision seeding script matching validation_plan.md section 3.1."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SEED_SPECS = [
    {
        "rule_type": "ai_retry_loop_waste",
        "service_name": "rag-support-bot",
        "decision": "accepted",
        "owner": "platform-team",
        "note": "Fixed retry policy with exponential backoff and jitter.",
    },
    {
        "rule_type": "infra_schedule",
        "service_name": "nightly-etl",
        "decision": "accepted",
        "owner": "data-eng",
        "note": "Staging ETL now stops at 20:00 ET.",
    },
    {
        "rule_type": "ai_model_routing",
        "service_name": "doc-summarizer",
        "decision": "rejected",
        "owner": "ai-platform",
        "note": "Output quality regression on legal summaries. Revisit with an eval harness.",
    },
]


def seed_decisions(base_url: str) -> list[dict[str, object]]:
    """Apply reference demo decisions idempotently over the REST API."""
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0) as client:
        resp = client.get("/recommendations", params={"status": "all", "limit": 200})
        resp.raise_for_status()
        items = resp.json()["items"]

        results: list[dict[str, object]] = []
        for spec in SEED_SPECS:
            match = next(
                (
                    item
                    for item in items
                    if item["rule_type"] == spec["rule_type"]
                    and item["service_name"] == spec["service_name"]
                ),
                None,
            )
            if match is None:
                continue
            dec_resp = client.post(
                f"/recommendations/{match['id']}/decision",
                json={
                    "decision": spec["decision"],
                    "owner": spec["owner"],
                    "note": spec["note"],
                },
            )
            dec_resp.raise_for_status()
            results.append(dec_resp.json())
        return results


def main() -> None:
    """CLI entrypoint to seed demo decisions against a running API server."""
    parser = argparse.ArgumentParser(description="Seed demo recommendation decisions.")
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000/api/v1",
        help="API v1 base URL.",
    )
    args = parser.parse_args()
    seeded = seed_decisions(args.base_url)
    print(f"Seeded {len(seeded)} decisions.")


if __name__ == "__main__":
    main()
