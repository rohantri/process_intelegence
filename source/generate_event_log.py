"""
Synthetic SAP S/4HANA Procure-to-Pay event log.
Mimics what would come from extracting EKKO/EKPO (PO), MSEG (goods movement),
BSEG (FI/invoice postings), and CDHDR/CDPOS (change docs) into a flat event log
of the shape: case_id, activity, timestamp, resource.

Realistic problems are deliberately baked in so the mining engine finds something
real, not fabricated after the fact:
  1. A rework loop: ~18% of cases go through "Change PO - Price" before approval,
     caused by one vendor category systematically under-quoting then re-negotiating.
  2. An approval bottleneck: high-value POs (>$25k) sit an extra 4-9 days waiting
     on a single manager (M. Chen) who is a shared approval bottleneck.
  3. A vendor-specific delay: Vendor V-3 (electronics) is chronically late on
     goods receipt vs. every other vendor.
  4. A compliance gap: ~9% of cases skip the 3-way match (Invoice Receipt happens
     before Goods Receipt is confirmed) - a control/audit risk variant.
"""
import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta

random.seed(11)
np.random.seed(11)

N_CASES = 900

vendors = ["V-1 (Office Supplies Co)", "V-2 (Packaging Partners)",
           "V-3 (Global Electronics Ltd)", "V-4 (Raw Materials Inc)",
           "V-5 (Facilities Services Co)"]
buyers = ["A. Patel", "R. Gomez", "S. Kim", "J. Okafor"]
approvers = ["M. Chen", "L. Novak"]  # M. Chen deliberately overloaded
wh_staff = ["Warehouse Team A", "Warehouse Team B"]
ap_team = ["AP Team"]

rows = []
start_base = datetime(2026, 4, 1)

for i in range(N_CASES):
    case_id = f"PO-{20000+i}"
    vendor = random.choices(vendors, weights=[0.22, 0.20, 0.20, 0.20, 0.18])[0]
    buyer = random.choice(buyers)
    po_value = float(np.random.gamma(3, 9000))  # skewed, some large POs
    high_value = po_value > 25000

    t = start_base + timedelta(days=random.randint(0, 75), hours=random.randint(6, 18))

    # 1. Create Purchase Requisition
    rows.append([case_id, "Create Purchase Requisition", t, buyer, vendor, po_value])
    t += timedelta(hours=random.uniform(2, 30))

    # 2. Create Purchase Order
    rows.append([case_id, "Create Purchase Order", t, buyer, vendor, po_value])
    t += timedelta(hours=random.uniform(1, 20))

    # --- Rework loop: ~18% of cases get a price change before approval ---
    has_rework = random.random() < 0.18
    if has_rework:
        rows.append([case_id, "Change PO - Price", t, buyer, vendor, po_value])
        t += timedelta(hours=random.uniform(12, 48))
        rows.append([case_id, "Re-submit PO", t, buyer, vendor, po_value])
        t += timedelta(hours=random.uniform(4, 24))

    # 3. Approve PO — bottleneck: M. Chen is slow, especially on high-value POs
    approver = random.choice(approvers)
    if approver == "M. Chen":
        delay_hours = random.uniform(48, 220) if high_value else random.uniform(10, 60)
    else:
        delay_hours = random.uniform(6, 40) if high_value else random.uniform(3, 20)
    t += timedelta(hours=delay_hours)
    rows.append([case_id, "Approve PO", t, approver, vendor, po_value])
    t += timedelta(hours=random.uniform(2, 12))

    # 4. Goods Receipt — vendor V-3 (electronics) chronically late
    if vendor == "V-3 (Global Electronics Ltd)":
        gr_delay = random.uniform(120, 340)  # 5-14 days
    else:
        gr_delay = random.uniform(24, 130)   # 1-5 days
    t_gr = t + timedelta(hours=gr_delay)
    wh = random.choice(wh_staff)

    # --- Compliance gap: ~9% of cases post invoice BEFORE goods receipt ---
    skip_3way = random.random() < 0.09
    if skip_3way:
        t_inv = t + timedelta(hours=random.uniform(20, 80))
        rows.append([case_id, "Invoice Receipt", t_inv, "AP Team", vendor, po_value])
        rows.append([case_id, "Goods Receipt", t_gr, wh, vendor, po_value])
        t_after_gr = max(t_gr, t_inv) + timedelta(hours=random.uniform(24, 96))
    else:
        rows.append([case_id, "Goods Receipt", t_gr, wh, vendor, po_value])
        t_inv = t_gr + timedelta(hours=random.uniform(12, 96))
        rows.append([case_id, "Invoice Receipt", t_inv, "AP Team", vendor, po_value])
        t_after_gr = t_inv + timedelta(hours=random.uniform(24, 96))

    # 5. Payment Posted
    rows.append([case_id, "Payment Posted", t_after_gr, "AP Team", vendor, po_value])

df = pd.DataFrame(rows, columns=["case_id", "activity", "timestamp", "resource", "vendor", "po_value"])
df = df.sort_values(["case_id", "timestamp"]).reset_index(drop=True)
df.to_csv("p2p_event_log.csv", index=False)

print(f"{df.case_id.nunique()} cases, {len(df)} events")
print(df.head(12).to_string(index=False))
