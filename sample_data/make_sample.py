"""Write ledger.csv: invented vendors and amounts, with known anomalies planted.

Run from the project root: python -m sample_data.make_sample
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

PATH = Path(__file__).with_name("ledger.csv")
HEADER = ["Invoice No", "Date", "Vendor", "Amount"]
APPROVAL_LIMIT = 5000
# vendor: (typical amount, spread)
VENDORS = {
    "Northwind Paper (sample)": (85, 0.9), "Bluebird Couriers (sample)": (40, 0.8),
    "Cedar IT Services (sample)": (1400, 1.0), "Harbour Catering (sample)": (320, 0.9),
    "Summit Travel (sample)": (650, 1.1), "Oakline Repairs (sample)": (480, 1.2),
    "Lantern Design (sample)": (1100, 0.9), "Quayside Supplies (sample)": (150, 1.2),
}


def build(size=1200, seed=4):
    """Return (rows, planted); planted maps check name -> spreadsheet row numbers."""
    rng = random.Random(seed)
    start = date(2025, 1, 1)
    names = list(VENDORS)
    rows = []
    for i in range(size):
        vendor = rng.choice(names)
        typical, spread = VENDORS[vendor]
        amount = round(typical * 2.718281828 ** rng.gauss(0, spread), 2)
        rows.append([f"INV-{i + 1:05d}", start + timedelta(days=rng.randrange(365)), vendor, max(amount, 1.0)])

    picks = rng.sample(range(size), 18)
    planted = {"same_invoice": [], "repeat_payment": [], "below_limit": [], "round_amount": [], "unusual_for_vendor": []}

    def sheet_row(i):
        return i + 2  # header is row 1

    for i in picks[:3]:
        rows.append([rows[i][0], rows[i][1] + timedelta(days=20), *rows[i][2:]])
        planted["same_invoice"] += [sheet_row(i), sheet_row(len(rows) - 1)]
    for k, i in enumerate(picks[3:6]):
        rows.append([f"INV-9{k:04d}", rows[i][1] + timedelta(days=3), *rows[i][2:]])
        planted["repeat_payment"] += [sheet_row(i), sheet_row(len(rows) - 1)]
    for i, amount in zip(picks[6:11], (4990.0, 4975.5, 4950.0, 4899.99, 4760.0)):
        rows[i][3] = amount
        planted["below_limit"].append(sheet_row(i))
    for i, amount in zip(picks[11:15], (2000.0, 3000.0, 7000.0, 9000.0)):
        rows[i][3] = amount
        planted["round_amount"].append(sheet_row(i))
    for i, amount in zip(picks[15:18], (18450.75, 21310.4, 16875.2)):
        rows[i][2:] = ["Bluebird Couriers (sample)", amount]
        planted["unusual_for_vendor"].append(sheet_row(i))
    return [[r[0], r[1].isoformat(), r[2], f"{r[3]:.2f}"] for r in rows], planted


if __name__ == "__main__":
    with PATH.open("w", newline="", encoding="utf-8") as file:
        csv.writer(file).writerows([HEADER, *build()[0]])
    print(f"Wrote {PATH}")
