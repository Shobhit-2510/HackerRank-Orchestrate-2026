# JSON fields in output.csv

Each `_json` cell contains an array of objects. Use `[]` for an empty list and `null` for a value you can't report. Use `0` for a measured zero.

## allocations_json

For each placement you’d fund, give the ad variant ID, the `scope_id` inside `scope`, and the amount in USD. The scope ID identifies the market, audience, and delivery settings.

```json
[
  {"ad_variant_id": "ad_12", "scope": {"scope_id": "scope_110"}, "allocation_usd": 55}
]
```

## decision_metrics_json

For each ad and placement, report the metric to optimize (`primary`) and the metric with a limit (`secondary`). Give both a `name`, `value`, `unit`, and `status`.

- `confirmed` means the result has settled by the cutoff.
- `pending` means the result is still expected.
- `unavailable` means there’s no usable value at the cutoff, for example when a report is missing or a denominator is zero.
- `partial_window` means the value covers part of the measurement window.
- `projected` means the value comes from a forecast.

For the secondary metric, give the `operator` and `limit`. Set `meets_limit` to `true` for a pass, `false` for a fail, or `null` if the evidence can’t establish either.

```json
[
  {
    "ad_variant_id": "ad_12",
    "scope": {"scope_id": "scope_110"},
    "primary": {"name": "cost_per_fulfilled_order", "value": 9, "unit": "USD", "status": "confirmed"},
    "secondary": {
      "name": "seven_day_uninstall_rate",
      "value": 4,
      "unit": "percent",
      "status": "confirmed",
      "operator": "<=",
      "limit": 10,
      "meets_limit": true
    }
  }
]
```

## creative_recommendations_json

Name the ad and the part you’d change or keep in `element`. Use `proposed_change` to say what you’d do. Use a `null` ad ID for a new idea with no base variant. When a timestamp, image detail, or line of copy matters, put it in `reference` and cite the source in `evidence_refs_json`.

```json
[
  {
    "ad_variant_id": "ad_13",
    "element": "video opening",
    "proposed_change": "Open with the Order ahead in the app phone shot.",
    "reference": "00:03–00:04"
  }
]
```

## comparisons_json

- `arms` lists the versions being compared.
- `varied` lists what differs between them.
- `held_fixed` lists what stays the same, such as the audience, offer, or spend per arm.

Use lists of strings for all three. For a completed test, set `status` to `analyzed`, use the recorded comparison and arm IDs, and give the result in `finding`. For a new test, use `proposed`, a `null` comparison ID, and short arm names. Put the result that would make you switch in `decision_rule`.

```json
[
  {
    "status": "proposed",
    "comparison_id": null,
    "arms": ["Current opening", "Phone shot first"],
    "varied": ["opening scene"],
    "held_fixed": ["Seattle audience", "placement", "copy", "CTA", "offer", "arm spend"],
    "decision_rule": "Switch if settled cost per fulfilled first order falls and the uninstall rate stays at or below 10%."
  }
]
```

If the request gives prices, include `estimated_cost_usd` for both arms and any fees, `available_for_test_usd` for the budget left after rollout, and `fits_budget` for whether the test fits. If there’s a deadline, use `fits_deadline` to say whether the result can settle in time. Include sample sizes and timing when they affect feasibility.

## evidence_refs_json

Use `source_id` for the record you relied on and `detail` for the claim it supports.

```json
[
  {"source_id": "secondary-report_02", "detail": "Boston text had one uninstall across 25 reviewed installs."}
]
```
