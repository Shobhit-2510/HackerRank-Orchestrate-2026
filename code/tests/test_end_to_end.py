"""Phase 6 end-to-end integration and evaluator tests."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = REPO_ROOT / "code"
DATASET_DIR = REPO_ROOT / "dataset"

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from evaluation.main import evaluate_submission  # noqa: E402
from main import run_pipeline  # noqa: E402
from serializer import OUTPUT_COLUMNS  # noqa: E402


def test_end_to_end_sample_subset_and_evaluator(tmp_path: Path) -> None:
    out_csv = tmp_path / "output.csv"
    traces = tmp_path / "traces.jsonl"
    eval_md = tmp_path / "evaluation.md"
    usage_md = tmp_path / "usage_report.md"

    results = run_pipeline(
        dataset_dir=DATASET_DIR,
        requests_csv=DATASET_DIR / "sample_marketing_requests.csv",
        output_csv=out_csv,
        traces_path=traces,
        use_llm=False,
    )
    assert len(results) == 37
    assert all(r.status != "failed" for r in results)

    with out_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == OUTPUT_COLUMNS
        rows = list(reader)
    assert len(rows) == 37

    summary = evaluate_submission(
        dataset_dir=DATASET_DIR,
        requests_csv=DATASET_DIR / "sample_marketing_requests.csv",
        output_csv=out_csv,
        traces_path=traces,
        eval_md_path=eval_md,
        usage_md_path=usage_md,
    )
    assert summary["all_passed"]
    assert summary["schema_pass"] == 37
    assert summary["budget_pass"] == 37
    assert eval_md.exists()
    assert usage_md.exists()
