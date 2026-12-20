import json
from datetime import datetime
from decimal import Decimal

FILE = "branch_b.json"


def convert(text):
    records, errors = [], []

    data = json.loads(text, parse_float=Decimal)

    for row in data["sales"]:
        receipt = row.get("check", "?")

        try:
            date = datetime.fromisoformat(
                row["closed_at"]
            ).date().isoformat()

            qty = int(row["item"]["count"])
            price = int(row["price_kop"])

            if price < 0:
                raise ValueError("Отрицательная цена")

            if qty <= 0:
                raise ValueError("Неверное количество")

            records.append({
                "date": date,
                "receipt": receipt,
                "sku": row["item"]["code"],
                "qty": qty,
                "sum_kop": price * qty,
                "branch": "b"
            })

        except Exception as error:
            errors.append(f"{receipt}: {error}")

    return records, errors
