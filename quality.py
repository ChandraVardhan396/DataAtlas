import os
import csv
from collections import defaultdict

CSV_FOLDER = "mysql_exports"


def analyze_csv(file_path):
    print(f"\nAnalyzing: {os.path.basename(file_path)}")
    print("=" * 60)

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

                # Atomicity Check → Row length consistency
                if len(row) != column_count:
                    issues.append(f"Atomicity violation: Row {row_count} has inconsistent column count")

                # Consistency Check → Null detection
                for i, value in enumerate(row):
                    if value.strip() == "":
                        column_null_count[header[i]] += 1

                # Isolation Check → Duplicate row detection
                row_tuple = tuple(row)
                if row_tuple in duplicate_rows:
                    issues.append(f"Isolation violation: Duplicate row detected at row {row_count}")
                else:
                    duplicate_rows.add(row_tuple)

    except Exception as e:
        issues.append(f"Durability violation: File corruption or read error → {str(e)}")

    # Data Quality Summary
    print(f"Total Rows: {row_count}")
    print(f"Total Columns: {len(header)}")

    print("\nNull Value Summary:")
    for col, count in column_null_count.items():
        percent = (count / row_count * 100) if row_count else 0
        if percent > 10:
            print(f"⚠ High null rate in column '{col}' → {percent:.2f}%")
        else:
            print(f"{col}: {percent:.2f}% null")

    if issues:
        print("\n⚠ Data Quality / ACID Alerts:")
        for issue in issues[:10]:  # limit output
            print("-", issue)
    else:
        print("\n✅ No major structural issues detected.")

    print("=" * 60)


def analyze_all_csv():
    if not os.path.exists(CSV_FOLDER):
        print("CSV folder not found.")
        return

    files = [f for f in os.listdir(CSV_FOLDER) if f.endswith(".csv")]

    for file in files:
        analyze_csv(os.path.join(CSV_FOLDER, file))


if __name__ == "__main__":
    analyze_all_csv()