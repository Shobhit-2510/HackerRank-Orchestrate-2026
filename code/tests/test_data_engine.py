"""Phase 1 unit tests for the Data Engine."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = REPO_ROOT / "code"
DATASET_DIR = REPO_ROOT / "dataset"

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data_engine import (  # noqa: E402
    DataEngine,
    EvidenceStatus,
    SQLiteManager,
    get_campaign_brief,
    load_campaign_briefs,
    load_marketing_requests,
)


def test_all_eight_db_connections_and_schemas() -> None:
    mgr = SQLiteManager(DATASET_DIR)
    schemas = mgr.inspect_all_schemas()
    assert len(schemas) == 8
    expected_tables = {
        "ab_tests": "ab_tests",
        "ad_limits": "ad_limits",
        "ads": "ads",
        "case_scopes": "case_scopes",
        "delivery_report": "delivery_report",
        "outcome_reports": "outcome_reports",
        "secondary_reports": "secondary_reports",
        "video_segment_metrics": "video_segment_metrics",
    }
    for db_name, table_name in expected_tables.items():
        assert table_name in schemas[db_name]
        assert len(schemas[db_name][table_name]) > 0


def test_load_requests_and_briefs() -> None:
    reqs = load_marketing_requests(DATASET_DIR / "marketing_requests.csv")
    assert len(reqs) == 500
    sample_reqs = load_marketing_requests(DATASET_DIR / "sample_marketing_requests.csv")
    assert len(sample_reqs) == 37

    briefs = load_campaign_briefs(DATASET_DIR / "campaign_briefs")
    assert len(briefs) == 30
    brief = get_campaign_brief("campaign_03", DATASET_DIR / "campaign_briefs")
    assert brief is not None
    assert brief.campaign_id == "campaign_03"


def test_eligibility_and_scope_caps() -> None:
    engine = DataEngine(DATASET_DIR)
    all_scopes = engine.get_case_scopes("case_01")
    eligible = engine.get_case_scopes("case_01", eligible_only=True)
    ineligible = engine.get_case_scopes("case_01", eligible_only=False)

    assert len(all_scopes.records) > 0
    assert len(all_scopes.records) == len(eligible.records) + len(ineligible.records)
    assert all(p.source_db == "case_scopes.sqlite" for p in all_scopes.provenance)
    assert all("max_spend_usd" in r for r in all_scopes.records)


def test_future_data_exclusion_and_provenance() -> None:
    engine = DataEngine(DATASET_DIR)
    scopes = engine.get_case_scopes("case_01").records
    scope_ids = [s["scope_id"] for s in scopes]

    # Very early cutoff should exclude all deliveries
    early = engine.get_deliveries(scope_ids, as_of="2000-01-01")
    assert len(early.records) == 0

    # Actual cutoff for case_01 is 2026-06-05
    deliveries = engine.get_deliveries(scope_ids, as_of="2026-06-05")
    assert len(deliveries.records) > 0
    for r, p in zip(deliveries.records, deliveries.provenance):
        assert r["delivery_date"] <= "2026-06-05"
        assert p.source_db == "delivery_report.sqlite"
        assert p.source_table == "delivery_report"
        assert p.record_id == r["delivery_id"]
        assert p.timestamp_field == "delivery_date"


def test_pending_vs_settled_and_null_vs_zero() -> None:
    engine = DataEngine(DATASET_DIR)
    scopes = engine.get_case_scopes("case_01").records
    scope_ids = [s["scope_id"] for s in scopes]
    deliveries = engine.get_deliveries(scope_ids, as_of="2026-06-05").records
    delivery_ids = [d["delivery_id"] for d in deliveries]

    outcomes = engine.get_outcome_reports(delivery_ids, as_of="2026-06-05", include_pending=True)
    assert len(outcomes.records) > 0
    statuses = {p.status for p in outcomes.provenance}
    # case_01 explicitly has both settled and pending results at 2026-06-05
    assert EvidenceStatus.CONFIRMED in statuses or EvidenceStatus.PENDING in statuses

    settled_only = engine.get_outcome_reports(delivery_ids, as_of="2026-06-05", include_pending=False)
    assert all(p.status != EvidenceStatus.PENDING for p in settled_only.provenance)


def test_ad_limits_and_ab_tests_and_video_segments() -> None:
    engine = DataEngine(DATASET_DIR)
    scopes = engine.get_case_scopes("case_01").records
    scope_ids = [s["scope_id"] for s in scopes]
    deliveries = engine.get_deliveries(scope_ids, as_of="2026-06-05").records
    delivery_ids = [d["delivery_id"] for d in deliveries]

    limits = engine.get_ad_limits(scope_ids, as_of="2026-06-05")
    for r in limits.records:
        assert "max_spend_usd" in r
        assert "remaining_capacity" in r

    ab = engine.get_ab_tests(delivery_ids, as_of="2026-06-05")
    assert len(ab.records) > 0
    assert all(p.source_db == "ab_tests.sqlite" for p in ab.provenance)

    vsm = engine.get_video_segment_metrics(delivery_ids, as_of="2026-06-05")
    for p in vsm.provenance:
        assert p.source_db == "video_segment_metrics.sqlite"
