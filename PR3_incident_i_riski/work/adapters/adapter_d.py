from datetime import datetime
from decimal import Decimal

FILE = "branch_d.txt"

def convert(text):
    records, errors = [], []

    for line in text.splitlines():
        if not line.strip():
            continue

        receipt = "?"

        try:
            row = dict(part.split("=", 1) for part in line.split("|"))
            receipt = row["N"]
            date = datetime.strptime(row["D"], "%d/%m/%Y").date().isoformat()
            qty = int(row["CNT"])
            total = Decimal(row["SUM"].replace(",", "."))

            if total < 0:
                raise ValueError("Отрицательная сумма")

            if qty <= 0:
                raise ValueError("Неверное количество")

            records.append({
                "date": date,
                "receipt": receipt,
                "sku": row["ART"],
                "qty": qty,
                "sum_kop": int(total * 100),
                "branch": "d"
            })

        except Exception as error:
            errors.append(f"{receipt}: {error}")

    return records, errors
