import os
import csv
from collections import defaultdict

CSV_FOLDER = "mysql_exports"

def analyze_csv_return_metrics(file_path):

    issues = []
    duplicate_rows = set()
    row_count = 0
    column_null_count = defaultdict(int)

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader)
            column_count = len(header)

            for row in reader:
                row_count += 1

                if len(row) != column_count:
                    issues.append("Atomicity violation")

                for i, value in enumerate(row):
                    if value.strip() == "":
                        column_null_count[header[i]] += 1

                row_tuple = tuple(row)
                if row_tuple in duplicate_rows:
                    issues.append("Duplicate row detected")
                else:
                    duplicate_rows.add(row_tuple)

    except Exception as e:
        issues.append(f"Durability violation: {str(e)}")
        header = []

    # Build metrics
    column_quality = {}

    for col in header:
        null_count = column_null_count[col]
        percent = (null_count / row_count * 100) if row_count else 0
        quality_score = max(0, 100 - percent)

        column_quality[col] = {
            "null_percent": percent,
            "quality_score": quality_score
        }

    return {
        "row_count": row_count,
        "issues": len(issues),
        "columns": column_quality
    }