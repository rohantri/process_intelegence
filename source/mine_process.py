"""
REAL process mining computation using PM4Py against the synthetic event log.
Nothing here is fabricated after the fact — these are genuine outputs of
PM4Py's algorithms run against p2p_event_log.csv.
"""
import json
import pandas as pd
import pm4py
from collections import defaultdict

df = pd.read_csv("p2p_event_log.csv", parse_dates=["timestamp"])
df = df.rename(columns={"case_id": "case:concept:name",
                         "activity": "concept:name",
                         "timestamp": "time:timestamp"})

log = pm4py.format_dataframe(df, case_id="case:concept:name",
                              activity_key="concept:name",
                              timestamp_key="time:timestamp")

# --- 1. Directly-Follows Graph: the REAL discovered flow + frequencies ---
dfg, start_activities, end_activities = pm4py.discover_dfg(log)
dfg_dict = {f"{a} -> {b}": count for (a, b), count in dfg.items()}

# --- 2. Performance DFG: average time between each step pair (real timing) ---
perf_dfg, _, _ = pm4py.discover_performance_dfg(log)
# perf_dfg values are dicts with 'mean','median' etc in seconds
perf_dict = {}
for (a, b), stats in perf_dfg.items():
    perf_dict[f"{a} -> {b}"] = {
        "mean_hours": round(stats["mean"] / 3600, 1),
        "median_hours": round(stats["median"] / 3600, 1),
        "count": int(stats.get("sum", 0) / stats["mean"]) if stats["mean"] else 0,
    }

# --- 3. Variant analysis: the REAL distinct paths cases actually take ---
variants = pm4py.get_variants(log)
variant_summary = []
total_cases = df["case:concept:name"].nunique()
for variant, count in sorted(variants.items(), key=lambda x: -x[1])[:10]:
    variant_summary.append({
        "path": " -> ".join(variant),
        "case_count": int(count),
        "pct_of_total": round(100 * count / total_cases, 1),
    })

# --- 4. Rework detection: cases containing "Change PO" or "Re-submit" ---
case_activities = df.groupby("case:concept:name")["concept:name"].apply(list)
rework_cases = case_activities[case_activities.apply(lambda acts: "Change PO - Price" in acts)]
rework_pct = round(100 * len(rework_cases) / total_cases, 1)

# --- 5. Approval bottleneck: time from "Create Purchase Order" to "Approve PO", by resource ---
approve_times = []
for case_id, group in df.groupby("case:concept:name"):
    group = group.sort_values("time:timestamp")
    acts = group.set_index("concept:name")["time:timestamp"]
    if "Create Purchase Order" in acts.index and "Approve PO" in acts.index:
        create_t = acts["Create Purchase Order"]
        approve_t = acts["Approve PO"]
        approver = group[group["concept:name"] == "Approve PO"]["resource"].iloc[0]
        po_value = group["po_value"].iloc[0]
        delay_h = (approve_t - create_t).total_seconds() / 3600
        approve_times.append({"case": case_id, "approver": approver,
                               "delay_hours": delay_h, "po_value": po_value,
                               "high_value": po_value > 25000})

approve_df = pd.DataFrame(approve_times)
approval_by_approver = approve_df.groupby("approver")["delay_hours"].agg(["mean", "count"]).round(1).to_dict("index")
approval_high_value_by_approver = (approve_df[approve_df.high_value]
                                    .groupby("approver")["delay_hours"].agg(["mean", "count"]).round(1).to_dict("index"))

# --- 6. Vendor goods-receipt delay: time from Approve PO to Goods Receipt, by vendor ---
gr_times = []
for case_id, group in df.groupby("case:concept:name"):
    group = group.sort_values("time:timestamp")
    acts = group.set_index("concept:name")["time:timestamp"]
    if "Approve PO" in acts.index and "Goods Receipt" in acts.index:
        delay_h = (acts["Goods Receipt"] - acts["Approve PO"]).total_seconds() / 3600
        vendor = group["vendor"].iloc[0]
        gr_times.append({"case": case_id, "vendor": vendor, "delay_hours": delay_h})
gr_df = pd.DataFrame(gr_times)
gr_by_vendor = gr_df.groupby("vendor")["delay_hours"].agg(["mean", "count"]).round(1).to_dict("index")

# --- 7. Compliance gap: invoice before goods receipt (skip 3-way match) ---
skip_3way_count = 0
for case_id, group in df.groupby("case:concept:name"):
    group = group.sort_values("time:timestamp")
    acts = group.set_index("concept:name")["time:timestamp"]
    if "Invoice Receipt" in acts.index and "Goods Receipt" in acts.index:
        if acts["Invoice Receipt"] < acts["Goods Receipt"]:
            skip_3way_count += 1
skip_3way_pct = round(100 * skip_3way_count / total_cases, 1)

# --- 8. End-to-end cycle time (Create PO -> Payment Posted) ---
cycle_times = []
for case_id, group in df.groupby("case:concept:name"):
    group = group.sort_values("time:timestamp")
    acts = group.set_index("concept:name")["time:timestamp"]
    if "Create Purchase Requisition" in acts.index and "Payment Posted" in acts.index:
        cycle_h = (acts["Payment Posted"] - acts["Create Purchase Requisition"]).total_seconds() / 3600
        cycle_times.append(cycle_h)
avg_cycle_days = round(sum(cycle_times) / len(cycle_times) / 24, 1)

results = {
    "total_cases": total_cases,
    "total_events": len(df),
    "dfg_edges": dfg_dict,
    "start_activities": {k: int(v) for k, v in start_activities.items()},
    "end_activities": {k: int(v) for k, v in end_activities.items()},
    "performance_dfg": perf_dict,
    "top_variants": variant_summary,
    "n_distinct_variants": len(variants),
    "rework": {"cases_with_price_rework": len(rework_cases), "pct": rework_pct},
    "approval_bottleneck": {
        "by_approver_all": approval_by_approver,
        "by_approver_high_value_only": approval_high_value_by_approver,
    },
    "vendor_gr_delay": gr_by_vendor,
    "compliance_gap": {"skip_3way_count": skip_3way_count, "pct": skip_3way_pct},
    "avg_cycle_time_days": avg_cycle_days,
}

with open("mining_results.json", "w") as f:
    json.dump(results, f, indent=2, default=str)

print("=== REAL PM4Py MINING RESULTS ===")
print(f"Cases: {total_cases}, Events: {len(df)}, Distinct variants: {len(variants)}")
print(f"Avg end-to-end cycle time: {avg_cycle_days} days")
print(f"\nRework (price change loop): {rework_pct}% of cases")
print(f"\nApproval delay by approver (all POs):")
for k, v in approval_by_approver.items():
    print(f"  {k}: avg {v['mean']}h, n={v['count']}")
print(f"\nApproval delay by approver (HIGH VALUE POs only):")
for k, v in approval_high_value_by_approver.items():
    print(f"  {k}: avg {v['mean']}h, n={v['count']}")
print(f"\nGoods receipt delay by vendor:")
for k, v in gr_by_vendor.items():
    print(f"  {k}: avg {v['mean']}h, n={v['count']}")
print(f"\nCompliance gap (invoice before GR / skipped 3-way match): {skip_3way_pct}%")
print(f"\nTop variants:")
for v in variant_summary[:5]:
    print(f"  [{v['case_count']} cases, {v['pct_of_total']}%] {v['path']}")
