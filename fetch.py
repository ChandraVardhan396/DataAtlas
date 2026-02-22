import mysql.connector
import csv
import os
import json
from datetime import datetime

# ==========================
# DATABASE CONFIG
# ==========================
def run_fetch_process(DB_CONFIG):

    OUTPUT_DIR = "mysql_exports"
    FETCH_SIZE = 10000

    SNAPSHOT_FILE = os.path.join(OUTPUT_DIR, "schema_snapshot.json")
    CHANGES_FILE = os.path.join(OUTPUT_DIR, "schema_changes.json")

    # ==========================
    # INIT
    # ==========================
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SHOW TABLES")
    tables = [row[f"Tables_in_{DB_CONFIG['database']}"] for row in cursor.fetchall()]

    print(f"Found {len(tables)} tables")

    schema_store = {}
    relationships_store = []
    database_report = {
        "database": DB_CONFIG["database"],
        "generated_at": datetime.utcnow().isoformat(),
        "total_tables": len(tables),
        "tables": []
    }

    # ==========================
    # HELPER FUNCTIONS
    # ==========================

    def get_columns_metadata(table_name):
        cursor.execute("""
            SELECT 
                COLUMN_NAME,
                DATA_TYPE,
                IS_NULLABLE,
                COLUMN_KEY,
                COLUMN_DEFAULT,
                EXTRA
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s
            AND TABLE_NAME = %s
        """, (DB_CONFIG["database"], table_name))
        return cursor.fetchall()


    def get_foreign_keys(table_name):
        cursor.execute("""
            SELECT 
                COLUMN_NAME,
                REFERENCED_TABLE_NAME,
                REFERENCED_COLUMN_NAME
            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = %s
            AND TABLE_NAME = %s
            AND REFERENCED_TABLE_NAME IS NOT NULL
        """, (DB_CONFIG["database"], table_name))
        return cursor.fetchall()


    def get_row_count(table_name):
        cursor.execute(f"SELECT COUNT(*) as count FROM `{table_name}`")
        return cursor.fetchone()["count"]


    def export_table_csv(table_name):
        table_cursor = conn.cursor()
        table_cursor.execute(f"SELECT * FROM `{table_name}`")

        column_names = [desc[0] for desc in table_cursor.description]
        file_path = os.path.join(OUTPUT_DIR, f"{table_name}.csv")

        with open(file_path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile, quoting=csv.QUOTE_ALL)
            writer.writerow(column_names)

            while True:
                rows = table_cursor.fetchmany(FETCH_SIZE)
                if not rows:
                    break
                writer.writerows(rows)

        table_cursor.close()


    # ==========================
    # SCHEMA NORMALIZATION
    # ==========================

    def normalize_schema(schema_store):
        normalized = {}

        for table, columns in schema_store.items():
            normalized[table] = {
                col["COLUMN_NAME"]: {
                    "type": col["DATA_TYPE"],
                    "nullable": col["IS_NULLABLE"],
                    "key": col["COLUMN_KEY"],
                    "default": col["COLUMN_DEFAULT"],
                    "extra": col["EXTRA"]
                }
                for col in columns
            }

        return normalized


    # ==========================
    # SCHEMA DIFF ENGINE
    # ==========================

    def detect_schema_changes(old_schema, new_schema):
        changes = {
            "new_tables": [],
            "removed_tables": [],
            "modified_tables": {}
        }

        old_tables = set(old_schema.keys())
        new_tables = set(new_schema.keys())

        changes["new_tables"] = list(new_tables - old_tables)
        changes["removed_tables"] = list(old_tables - new_tables)

        common_tables = old_tables & new_tables

        for table in common_tables:
            old_cols = old_schema[table]
            new_cols = new_schema[table]

            old_col_set = set(old_cols.keys())
            new_col_set = set(new_cols.keys())

            added_cols = list(new_col_set - old_col_set)
            removed_cols = list(old_col_set - new_col_set)

            modified_cols = []

            for col in old_col_set & new_col_set:
                if old_cols[col] != new_cols[col]:
                    modified_cols.append({
                        "column": col,
                        "old": old_cols[col],
                        "new": new_cols[col]
                    })

            if added_cols or removed_cols or modified_cols:
                changes["modified_tables"][table] = {
                    "added_columns": added_cols,
                    "removed_columns": removed_cols,
                    "modified_columns": modified_cols
                }

        return changes


    # ==========================
    # MAIN PROCESS
    # ==========================

    for table_name in tables:
        print(f"\nProcessing table: {table_name}")

        export_table_csv(table_name)

        columns = get_columns_metadata(table_name)
        foreign_keys = get_foreign_keys(table_name)
        row_count = get_row_count(table_name)

        schema_store[table_name] = columns

        for fk in foreign_keys:
            relationships_store.append({
                "table": table_name,
                "column": fk["COLUMN_NAME"],
                "references_table": fk["REFERENCED_TABLE_NAME"],
                "references_column": fk["REFERENCED_COLUMN_NAME"]
            })

        database_report["tables"].append({
            "table_name": table_name,
            "row_count": row_count,
            "column_count": len(columns)
        })

        print(f"Finished: {table_name}")


    # ==========================
    # SCHEMA CHANGE DETECTION
    # ==========================

    current_schema_normalized = normalize_schema(schema_store)

    if os.path.exists(SNAPSHOT_FILE):
        with open(SNAPSHOT_FILE, "r") as f:
            old_schema = json.load(f)

        schema_changes = detect_schema_changes(old_schema, current_schema_normalized)

        with open(CHANGES_FILE, "w") as f:
            json.dump(schema_changes, f, indent=4)

        print("\nSchema change detection complete.")
    else:
        schema_changes = {
            "message": "No previous snapshot found. Baseline created."
        }

        with open(CHANGES_FILE, "w") as f:
            json.dump(schema_changes, f, indent=4)

        print("\nNo previous snapshot found. Baseline created.")

    # Save new snapshot
    with open(SNAPSHOT_FILE, "w") as f:
        json.dump(current_schema_normalized, f, indent=4)


    # ==========================
    # SAVE ARTIFACTS
    # ==========================

    with open(os.path.join(OUTPUT_DIR, "schema.json"), "w") as f:
        json.dump(schema_store, f, indent=4)

    with open(os.path.join(OUTPUT_DIR, "relationships.json"), "w") as f:
        json.dump(relationships_store, f, indent=4)

    with open(os.path.join(OUTPUT_DIR, "database_report.json"), "w") as f:
        json.dump(database_report, f, indent=4)


    # ==========================
    # GENERATE MARKDOWN SUMMARY
    # ==========================

    md_path = os.path.join(OUTPUT_DIR, "summary.md")
    with open(md_path, "w", encoding="utf-8") as md:
        md.write(f"# Database Documentation: {DB_CONFIG['database']}\n\n")
        md.write(f"Generated at: {database_report['generated_at']}\n\n")

        for table in database_report["tables"]:
            md.write(f"## Table: {table['table_name']}\n")
            md.write(f"- Rows: {table['row_count']}\n")
            md.write(f"- Columns: {table['column_count']}\n\n")

            md.write("| Column | Type | Nullable | Key | Extra |\n")
            md.write("|--------|------|----------|-----|-------|\n")

            for col in schema_store[table["table_name"]]:
                md.write(
                    f"| {col['COLUMN_NAME']} | "
                    f"{col['DATA_TYPE']} | "
                    f"{col['IS_NULLABLE']} | "
                    f"{col['COLUMN_KEY']} | "
                    f"{col['EXTRA']} |\n"
                )

            md.write("\n\n")


    # ==========================
    # CLEANUP
    # ==========================

    cursor.close()
    conn.close()

    print("\nAll tables exported + metadata + schema change detection complete 🚀")