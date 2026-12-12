"""Point-in-time read-only query tools for all 8 SQLite databases."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .models import DataQualityFlag, EvidenceProvenance, EvidenceStatus, QueryResult
from .sqlite_manager import SQLiteManager


def _classify_settlement(
    reported_on: Optional[str],
    settles_on: Optional[str],
    as_of: str,
    value_is_null: bool = False,
) -> EvidenceStatus:
    """Classify point-in-time status using reported_on, settles_on, and as_of."""
    if reported_on and reported_on > as_of:
        return EvidenceStatus.UNAVAILABLE
    if settles_on and settles_on > as_of:
        return EvidenceStatus.PENDING
    if value_is_null:
        return EvidenceStatus.UNAVAILABLE
    return EvidenceStatus.CONFIRMED


class DataEngine:
    """Read-only point-in-time query interface across all 8 SQLite databases."""

    def __init__(self, dataset_dir: str | Path) -> None:
        self.db = SQLiteManager(dataset_dir)

    def get_case_scopes(
        self, case_id: str, eligible_only: Optional[bool] = None
    ) -> QueryResult:
        """Retrieve case_scopes for a case_id, optionally filtering by eligibility."""
        sql = "SELECT * FROM case_scopes WHERE case_id = ?"
        params: list[Any] = [case_id]
        if eligible_only is True:
            sql += " AND eligible = 1"
        elif eligible_only is False:
            sql += " AND eligible = 0"

        with self.db.connect("case_scopes") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov = [
            EvidenceProvenance(
                source_db="case_scopes.sqlite",
                source_table="case_scopes",
                record_id=r["scope_id"],
                foreign_keys={"case_id": r["case_id"]},
                status=EvidenceStatus.CONFIRMED,
            )
            for r in rows
        ]
        flags: list[DataQualityFlag] = []
        if not rows:
            flags.append(
                DataQualityFlag(
                    flag_type="missing_record",
                    detail=f"No case_scopes found for case_id={case_id}",
                )
            )
        return QueryResult(records=rows, provenance=prov, quality_flags=flags)

    def get_ads(
        self, campaign_id: Optional[str] = None, ad_ids: Optional[list[str]] = None
    ) -> QueryResult:
        """Retrieve ads by campaign_id and/or ad_ids."""
        clauses: list[str] = []
        params: list[Any] = []
        if campaign_id is not None:
            clauses.append("campaign_id = ?")
            params.append(campaign_id)
        if ad_ids:
            placeholders = ",".join("?" for _ in ad_ids)
            clauses.append(f"ad_id IN ({placeholders})")
            params.extend(ad_ids)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM ads {where}"

        with self.db.connect("ads") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov = [
            EvidenceProvenance(
                source_db="ads.sqlite",
                source_table="ads",
                record_id=r["ad_id"],
                foreign_keys={"campaign_id": r["campaign_id"]},
                status=EvidenceStatus.CONFIRMED,
            )
            for r in rows
        ]
        return QueryResult(records=rows, provenance=prov)

    def get_ad_limits(
        self, scope_ids: list[str], as_of: str
    ) -> QueryResult:
        """Retrieve ad_limits visible as of `as_of` (reported_on <= as_of and effective_on <= as_of)."""
        if not scope_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in scope_ids)
        sql = (
            f"SELECT * FROM ad_limits WHERE scope_id IN ({placeholders}) "
            "AND (reported_on IS NULL OR reported_on <= ?) "
            "AND (effective_on IS NULL OR effective_on <= ?)"
        )
        params: list[Any] = [*scope_ids, as_of, as_of]
        with self.db.connect("ad_limits") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov = [
            EvidenceProvenance(
                source_db="ad_limits.sqlite",
                source_table="ad_limits",
                record_id=r["limit_id"],
                foreign_keys={"scope_id": r["scope_id"], "ad_id": r["ad_id"]},
                timestamp_field="effective_on",
                timestamp_value=r.get("effective_on"),
                status=EvidenceStatus.CONFIRMED,
            )
            for r in rows
        ]
        return QueryResult(records=rows, provenance=prov)

    def get_deliveries(
        self, scope_ids: list[str], as_of: str
    ) -> QueryResult:
        """Retrieve delivery_report rows with delivery_date <= as_of."""
        if not scope_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in scope_ids)
        sql = (
            f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders}) "
            "AND delivery_date <= ?"
        )
        params: list[Any] = [*scope_ids, as_of]
        with self.db.connect("delivery_report") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov: list[EvidenceProvenance] = []
        flags: list[DataQualityFlag] = []
        seen_ids: set[str] = set()
        for r in rows:
            did = r["delivery_id"]
            if did in seen_ids:
                flags.append(
                    DataQualityFlag(
                        flag_type="duplicate_record",
                        detail=f"Duplicate delivery_id={did}",
                        record_ids=[did],
                    )
                )
            seen_ids.add(did)
            if r.get("impressions") == 0:
                flags.append(
                    DataQualityFlag(
                        flag_type="measured_zero",
                        detail=f"delivery_id={did} has measured 0 impressions",
                        record_ids=[did],
                    )
                )
            prov.append(
                EvidenceProvenance(
                    source_db="delivery_report.sqlite",
                    source_table="delivery_report",
                    record_id=did,
                    foreign_keys={"scope_id": r["scope_id"], "ad_id": r["ad_id"]},
                    timestamp_field="delivery_date",
                    timestamp_value=r["delivery_date"],
                    status=EvidenceStatus.CONFIRMED,
                )
            )
        return QueryResult(records=rows, provenance=prov, quality_flags=flags)

    def get_outcome_reports(
        self, delivery_ids: list[str], as_of: str, include_pending: bool = True
    ) -> QueryResult:
        """Retrieve outcome_reports with reported_on <= as_of, tagging settled vs pending."""
        if not delivery_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in delivery_ids)
        sql = (
            f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders}) "
            "AND reported_on <= ?"
        )
        params: list[Any] = [*delivery_ids, as_of]
        with self.db.connect("outcome_reports") as conn:
            raw_rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        rows: list[dict[str, Any]] = []
        prov: list[EvidenceProvenance] = []
        flags: list[DataQualityFlag] = []
        for r in raw_rows:
            status = _classify_settlement(
                r.get("reported_on"),
                r.get("settles_on"),
                as_of,
                value_is_null=(r.get("count") is None),
            )
            if not include_pending and status == EvidenceStatus.PENDING:
                continue
            r["_status"] = status.value
            rows.append(r)
            if r.get("count") is None:
                flags.append(
                    DataQualityFlag(
                        flag_type="null_value",
                        detail=f"outcome_reports {r['report_id']} has NULL count",
                        record_ids=[r["report_id"]],
                    )
                )
            elif r.get("count") == 0 and status == EvidenceStatus.CONFIRMED:
                flags.append(
                    DataQualityFlag(
                        flag_type="measured_zero",
                        detail=f"outcome_reports {r['report_id']} has measured 0 count",
                        record_ids=[r["report_id"]],
                    )
                )
            prov.append(
                EvidenceProvenance(
                    source_db="outcome_reports.sqlite",
                    source_table="outcome_reports",
                    record_id=r["report_id"],
                    foreign_keys={"delivery_id": r["delivery_id"]},
                    timestamp_field="settles_on",
                    timestamp_value=r.get("settles_on") or r.get("reported_on"),
                    status=status,
                )
            )
        return QueryResult(records=rows, provenance=prov, quality_flags=flags)

    def get_secondary_reports(
        self, delivery_ids: list[str], as_of: str, include_pending: bool = True
    ) -> QueryResult:
        """Retrieve secondary_reports with reported_on <= as_of, tagging settled vs pending."""
        if not delivery_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in delivery_ids)
        sql = (
            f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders}) "
            "AND reported_on <= ?"
        )
        params: list[Any] = [*delivery_ids, as_of]
        with self.db.connect("secondary_reports") as conn:
            raw_rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        rows: list[dict[str, Any]] = []
        prov: list[EvidenceProvenance] = []
        flags: list[DataQualityFlag] = []
        for r in raw_rows:
            is_null = r.get("numerator") is None or r.get("denominator") is None
            status = _classify_settlement(
                r.get("reported_on"), r.get("settles_on"), as_of, value_is_null=is_null
            )
            if not include_pending and status == EvidenceStatus.PENDING:
                continue
            r["_status"] = status.value
            rows.append(r)
            if is_null:
                flags.append(
                    DataQualityFlag(
                        flag_type="null_value",
                        detail=f"secondary_reports {r['report_id']} has NULL numerator/denominator",
                        record_ids=[r["report_id"]],
                    )
                )
            prov.append(
                EvidenceProvenance(
                    source_db="secondary_reports.sqlite",
                    source_table="secondary_reports",
                    record_id=r["report_id"],
                    foreign_keys={"delivery_id": r["delivery_id"]},
                    timestamp_field="settles_on",
                    timestamp_value=r.get("settles_on") or r.get("reported_on"),
                    status=status,
                )
            )
        return QueryResult(records=rows, provenance=prov, quality_flags=flags)

    def get_ab_tests(
        self, delivery_ids: list[str], as_of: str
    ) -> QueryResult:
        """Retrieve ab_tests for delivery_ids with reported_on <= as_of."""
        if not delivery_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in delivery_ids)
        sql = (
            f"SELECT * FROM ab_tests WHERE delivery_id IN ({placeholders}) "
            "AND reported_on <= ?"
        )
        params: list[Any] = [*delivery_ids, as_of]
        with self.db.connect("ab_tests") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov = [
            EvidenceProvenance(
                source_db="ab_tests.sqlite",
                source_table="ab_tests",
                record_id=f"{r['comparison_id']}:{r['arm_id']}:{r['delivery_id']}",
                foreign_keys={
                    "comparison_id": r["comparison_id"],
                    "delivery_id": r["delivery_id"],
                },
                timestamp_field="reported_on",
                timestamp_value=r["reported_on"],
                status=EvidenceStatus.CONFIRMED,
            )
            for r in rows
        ]
        return QueryResult(records=rows, provenance=prov)

    def get_video_segment_metrics(
        self, delivery_ids: list[str], as_of: str
    ) -> QueryResult:
        """Retrieve video_segment_metrics for delivery_ids with reported_on <= as_of."""
        if not delivery_ids:
            return QueryResult()
        placeholders = ",".join("?" for _ in delivery_ids)
        sql = (
            f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({placeholders}) "
            "AND reported_on <= ?"
        )
        params: list[Any] = [*delivery_ids, as_of]
        with self.db.connect("video_segment_metrics") as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        prov = [
            EvidenceProvenance(
                source_db="video_segment_metrics.sqlite",
                source_table="video_segment_metrics",
                record_id=r["segment_report_id"],
                foreign_keys={"delivery_id": r["delivery_id"]},
                timestamp_field="reported_on",
                timestamp_value=r["reported_on"],
                status=EvidenceStatus.CONFIRMED,
            )
            for r in rows
        ]
        return QueryResult(records=rows, provenance=prov)
