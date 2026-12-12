"""Loaders for marketing_requests.csv and campaign_briefs/*.md."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Optional

from .models import CampaignBrief, MarketingRequest


def _parse_optional_float(val: str) -> Optional[float]:
    val = val.strip()
    if not val:
        return None
    return float(val)


def load_marketing_requests(csv_path: str | Path) -> list[MarketingRequest]:
    """Load marketing requests from a CSV file without modifying it."""
    path = Path(csv_path)
    requests: list[MarketingRequest] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            requests.append(
                MarketingRequest(
                    case_id=row["case_id"].strip(),
                    campaign_id=row["campaign_id"].strip(),
                    question=row["question"].strip(),
                    as_of=row["as_of"].strip(),
                    decision_deadline=row.get("decision_deadline", "").strip() or None,
                    budget_usd=float(row["budget_usd"]),
                    objective=row["objective"].strip(),
                    success_event=row["success_event"].strip(),
                    outcome_value_usd=_parse_optional_float(row.get("outcome_value_usd", "")),
                    incentive_cost_usd=_parse_optional_float(row.get("incentive_cost_usd", "")),
                    secondary_metric=row.get("secondary_metric", "").strip() or None,
                    secondary_operator=row.get("secondary_operator", "").strip() or None,
                    secondary_limit_pct=_parse_optional_float(row.get("secondary_limit_pct", "")),
                )
            )
    return requests


def _extract_field(text: str, label: str) -> Optional[str]:
    pattern = rf"-\s+\*\*{re.escape(label)}\*\*\s+(.+)"
    m = re.search(pattern, text)
    return m.group(1).strip() if m else None


def _extract_usd(val: Optional[str]) -> Optional[float]:
    if not val:
        return None
    m = re.search(r"USD\s*([0-9]+(?:\.[0-9]+)?)", val)
    return float(m.group(1)) if m else None


def load_campaign_briefs(briefs_dir: str | Path) -> dict[str, CampaignBrief]:
    """Load all markdown campaign briefs keyed by campaign_id."""
    directory = Path(briefs_dir)
    briefs: dict[str, CampaignBrief] = {}
    for md_path in sorted(directory.glob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else md_path.stem

        cid_match = re.search(r"\*\*Campaign ID\*\*\s+`([^`]+)`", text)
        if not cid_match:
            continue
        campaign_id = cid_match.group(1).strip()

        about_match = re.search(
            r"##\s+What the campaign is about\s*\n+(.*?)(?=\n##|\Z)",
            text,
            re.DOTALL,
        )
        about = about_match.group(1).strip() if about_match else ""

        briefs[campaign_id] = CampaignBrief(
            campaign_id=campaign_id,
            title=title,
            about=about,
            primary_metric=_extract_field(text, "Primary metric"),
            qualifying_outcome=_extract_field(text, "Qualifying outcome"),
            total_budget_usd=_extract_usd(_extract_field(text, "Total budget")),
            testing_allowance_usd=_extract_usd(_extract_field(text, "Testing allowance")),
            decision_deadline=_extract_field(text, "Decision deadline"),
            raw_text=text,
            file_path=str(md_path),
        )
    return briefs


def get_campaign_brief(campaign_id: str, briefs_dir: str | Path) -> Optional[CampaignBrief]:
    """Retrieve a single campaign brief by campaign_id."""
    return load_campaign_briefs(briefs_dir).get(campaign_id)
