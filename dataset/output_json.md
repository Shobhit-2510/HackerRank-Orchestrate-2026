# JSON fields in output.csv

Write a JSON array in each of the five `_json` columns. Use `[]` when there are no entries, `null` for a pending or undefined value, and `0` for a measured zero. 

## allocations_json

```json
[
  {"ad_variant_id": "ad_12", "scope": {"scope_id": "scope_110"}, "allocation_usd": 55}
]
```

## decision_metrics_json

Give the primary and secondary metrics that support the decision. Include `name`, `value`, `unit`, and `status` for each. Common statuses are `confirmed`, `pending`, and `unavailable`. Include the secondary limit and whether the evidence meets it.

```json
[
  {
    "ad_variant_id": "ad_12",
    "scope": {"scope_id": "scope_110"},
    "primary": {"name": "cost_per_fulfilled_order", "value": 9, "unit": "USD", "status": "confirmed"},
    "secondary": {
      "name": "seven_day_uninstall_rate", "value": 4, "unit": "percent", "status": "confirmed",
      "operator": "<=", "limit": 10, "meets_limit": true
    }
  }
]
```

## creative_recommendations_json

Name the ad, the element, and what to keep, edit, or make. Use `null` for `ad_variant_id` if a new creative has no existing variant as its base. Include the evidence in `evidence_refs_json`. Add a `reference` when a timestamp, image detail, or line of copy matters.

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

Give the status, comparison ID, arms, what changes, and what stays fixed. Use arrays of strings for `arms`, `varied`, and `held_fixed`.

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

For a completed test, use `status: "analyzed"`, its recorded comparison and arm IDs, and a `finding` explaining the result. For a proposed test, use a `null` comparison ID and a `decision_rule`. If prices are supplied, include `estimated_cost_usd`, `available_for_test_usd`, and `fits_budget`. If the request gives a deadline for the result, include `fits_deadline`. Include sample sizes and timing when they affect feasibility.

## evidence_refs_json

Give each decisive source’s ID and a short note on the claim it supports.

```json
[
  {"source_id": "secondary-report_02", "detail": "Boston text had one uninstall across 25 reviewed installs."}
]
```
