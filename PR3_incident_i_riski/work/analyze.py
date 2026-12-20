from pathlib import Path
from collections import Counter
from decimal import Decimal
import re

LOGS = Path(__file__).resolve().parent / "logs"

rows = []
for file in LOGS.glob("*.log"):
    rows.extend(file.read_text(encoding="utf-8").splitlines())

rows.sort()

sales = {}
affected = set()
errors = Counter()
messages = Counter()
events = []

for row in rows:
    req = re.search(r"req=(\w+)", row)

    if "sale_closed" in row and req:
        sales[req.group(1)] = row

    if " ERROR " in row:
        parts = row.split()
        errors[parts[3]] += 1
        messages[" ".join(parts[3:5])] += 1

    if any(x in row for x in (
        "parse_error", "write_failed", "timeout waiting=core"
    )):
        if req:
            affected.add(req.group(1))
        events.append(row)

total = sum(
    (Decimal(re.search(r"sum=([\d.]+)", sales[r]).group(1))
     for r in affected if r in sales),
    Decimal("0")
)

print("=== ERRORS BY SERVICE ===")
for service, count in errors.items():
    print(service, count)

print("=== ERROR MESSAGES ===")
for message, count in messages.items():
    print(message, count)

print("Total ERROR:", sum(errors.values()))
print("Affected receipts:", len(affected))
print("Affected sum:", total)

print("=== FIRST FAILURE ===")
if events:
    print(events[0])
    req = re.search(r"req=(\w+)", events[0]).group(1)
    print("=== REQUEST CHAIN ===")
    for row in rows:
        if "req=" + req in row:
            print(row)

print("=== KEY EVENTS ===")
for row in rows:
    if any(x in row for x in (
        "update_installed", "config_loaded", "config_changed",
        "disk_usage", "report_check", "user_complaint",
        "manual_", "workaround_applied", "index_corrupted",
        "service_restart", "journal_missing",
        "integrity_check", "duplicate_receipt"
    )):
        print(row)
