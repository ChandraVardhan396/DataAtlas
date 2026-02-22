import os
import csv
import json
import torch
from datetime import datetime
from transformers import AutoTokenizer, AutoModelForCausalLM

# ==========================
# CONFIG
# ==========================
MODEL_PATH = "./model"
CSV_FOLDER = "mysql_exports"
MAX_MATCH_ROWS = 5

QUERY_LOG_FILE = os.path.join(CSV_FOLDER, "query_logs.json")
AI_EXPLANATION_FILE = os.path.join(CSV_FOLDER, "ai_explanations.json")

# ==========================
# LOAD MODEL
# ==========================
print("Loading Qwen2.5-3B-Instruct...")

tokenizer = AutoTokenizer.from_pretrained(
    MODEL_PATH,
    trust_remote_code=True
)

model = AutoModelForCausalLM.from_pretrained(
    MODEL_PATH,
    torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
    device_map="auto",
    trust_remote_code=True
)

model.eval()
print("Model loaded successfully.\n")


# ==========================
# BUILD SCHEMA INDEX
# ==========================
def build_schema_index():
    schema = {}
    for file in os.listdir(CSV_FOLDER):
        if file.endswith(".csv"):
            path = os.path.join(CSV_FOLDER, file)
            with open(path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                schema[file.replace(".csv", "")] = reader.fieldnames
    return schema


# ==========================
# SAVE STRUCTURED QUERY
# ==========================
def save_structured_query(structured_query, suggested_sql):

    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "structured_query": structured_query,
        "suggested_sql": suggested_sql
    }

    if os.path.exists(QUERY_LOG_FILE):
        with open(QUERY_LOG_FILE, "r") as f:
            logs = json.load(f)
    else:
        logs = []

    logs.append(entry)

    with open(QUERY_LOG_FILE, "w") as f:
        json.dump(logs, f, indent=4)


# ==========================
# QWEN STRUCTURED PARSER
# ==========================
def extract_query_structure(user_query, schema_index):

    system_prompt = f"""
You are a database query parser.

Available tables and columns:
{json.dumps(schema_index, indent=2)}

Return ONLY valid JSON in this format:

{{
  "entity": "",
  "filters": [
    {{"column": "", "operator": "", "value": ""}}
  ]
}}

Allowed operators: =, LIKE, >, <, >=, <=
If unsure, choose the most relevant table.
Do not explain.
Return only JSON.
"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_query}
    ]

    text = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True
    )

    inputs = tokenizer(text, return_tensors="pt").to(model.device)

    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=200,
            temperature=0.0,
            do_sample=False
        )

    response = tokenizer.decode(
        outputs[0][inputs.input_ids.shape[-1]:],
        skip_special_tokens=True
    )

    try:
        start = response.find("{")
        end = response.rfind("}") + 1
        return json.loads(response[start:end])
    except:
        print("Model output parsing failed:")
        print(response)
        return None


# ==========================
# APPLY FILTERS
# ==========================
def apply_filters(row, filters):

    for f in filters:
        col = f["column"]
        op = f["operator"]
        val = f["value"]

        if col not in row:
            return False

        cell = row[col] if row[col] else ""

        try:
            if op == "=" and cell != val:
                return False

            elif op == "LIKE" and val.lower() not in cell.lower():
                return False

            elif op == ">" and float(cell) <= float(val):
                return False

            elif op == "<" and float(cell) >= float(val):
                return False

            elif op == ">=" and float(cell) < float(val):
                return False

            elif op == "<=" and float(cell) > float(val):
                return False

        except:
            return False

    return True


# ==========================
# SEARCH TABLE
# ==========================
def search_table(entity, filters):

    file_path = os.path.join(CSV_FOLDER, entity + ".csv")

    if not os.path.exists(file_path):
        print(f"Table {entity} not found.")
        return None

    matches = []
    total_rows = 0

    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames

        for row in reader:
            total_rows += 1
            if apply_filters(row, filters):
                if len(matches) < MAX_MATCH_ROWS:
                    matches.append(row)

    return {
        "table_name": entity,
        "total_rows": total_rows,
        "match_count": len(matches),
        "columns": columns,
        "matching_rows_sample": matches
    }


# ==========================
# SQL GENERATOR
# ==========================
def generate_sql(entity, filters):

    clauses = []
    for f in filters:
        col = f["column"]
        op = f["operator"]
        val = f["value"]

        if op == "LIKE":
            clauses.append(f"{col} LIKE '%{val}%'")
        else:
            clauses.append(f"{col} {op} '{val}'")

    where_sql = " AND ".join(clauses)
    return f"SELECT * FROM {entity} WHERE {where_sql};"


# ==========================
# AI EXPLANATION GENERATOR
# ==========================
def generate_ai_explanation(result, structured_query=None):

    table = result["table_name"]
    total_rows = result["total_rows"]
    match_count = result["match_count"]
    rows = result["matching_rows_sample"]

    explanation_lines = []

    # ------------------------------
    # WHAT WAS SEARCHED
    # ------------------------------
    explanation_lines.append("Sure, let me explain the database result in simple terms:\n")

    explanation_lines.append("### What Was Searched:")

    if structured_query and structured_query.get("filters"):
        filters = structured_query["filters"]

        filter_text = []
        for f in filters:
            filter_text.append(
                f"{f['column']} {f['operator']} {f['value']}"
            )

        explanation_lines.append(
            f"A search was performed on the `{table}` table "
            f"with the condition(s): {' AND '.join(filter_text)}."
        )
    else:
        explanation_lines.append(
            f"A search was performed on the `{table}` table."
        )

    # ------------------------------
    # WHAT WAS FOUND
    # ------------------------------
    explanation_lines.append("\n### What Was Found:")
    explanation_lines.append(
        f"The table contains {total_rows} total rows."
    )
    explanation_lines.append(
        f"The search returned {match_count} matching row(s)."
    )

    # ------------------------------
    # SHOW MATCH DETAILS
    # ------------------------------
    if rows:
        explanation_lines.append("\n### Matching Row Details:")

        for i, row in enumerate(rows, 1):
            explanation_lines.append(f"\nMatch {i}:")
            for key, value in row.items():
                explanation_lines.append(f"- {key}: {value if value else 'Not provided'}")

    # ------------------------------
    # CHECK DUPLICATES
    # ------------------------------
    unique_rows = {tuple(r.items()) for r in rows}

    explanation_lines.append("\n### Duplicates:")

    if len(unique_rows) < match_count:
        explanation_lines.append(
            "Duplicate entries were detected. Some rows contain identical data."
        )
        explanation_lines.append(
            "This may indicate repeated records in the dataset."
        )
    else:
        explanation_lines.append(
            "No duplicate entries were detected among the matching results."
        )

    # ------------------------------
    # POTENTIAL ISSUES
    # ------------------------------
    explanation_lines.append("\n### Potential Issues:")

    if match_count == 0:
        explanation_lines.append(
            "No matching records were found. The search criteria may be too strict."
        )
    elif len(unique_rows) < match_count:
        explanation_lines.append(
            "Duplicate records could cause confusion in reporting or analytics."
        )
    else:
        explanation_lines.append(
            "No immediate data quality issues were detected in the matching rows."
        )

    explanation_lines.append("\n### Summary:")
    explanation_lines.append(
        f"- Search performed on `{table}` table."
    )
    explanation_lines.append(
        f"- {match_count} matching row(s) found out of {total_rows} total rows."
    )

    explanation = "\n".join(explanation_lines)

    # ------------------------------
    # SAVE LOG (same as before)
    # ------------------------------
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "table": table,
        "match_count": match_count,
        "explanation": explanation
    }

    if os.path.exists(AI_EXPLANATION_FILE):
        with open(AI_EXPLANATION_FILE, "r") as f:
            logs = json.load(f)
    else:
        logs = []

    logs.append(entry)

    with open(AI_EXPLANATION_FILE, "w") as f:
        json.dump(logs, f, indent=4)

    return explanation


# ==========================
# MAIN
# ==========================

def run_query(user_query: str):
    schema_index = build_schema_index()

    structured_query = extract_query_structure(user_query, schema_index)

    if not structured_query:
        return {"error": "Could not interpret query."}

    entity = structured_query["entity"]
    filters = structured_query["filters"]

    result = search_table(entity, filters)

    if not result or result["match_count"] == 0:
        return {"error": "No matching rows found."}

    sql = generate_sql(entity, filters)

    save_structured_query(structured_query, sql)

    explanation = generate_ai_explanation(result)

    return {
        "structured_query": structured_query,
        "suggested_sql": sql,
        "result": result,
        "explanation": explanation
    }


if __name__ == "__main__":

    user_query = input("Ask your database question: ").strip()

    schema_index = build_schema_index()

    structured_query = extract_query_structure(user_query, schema_index)

    if not structured_query:
        print("Could not interpret query.")
        exit()

    print("\nStructured Query:")
    print(json.dumps(structured_query, indent=2))

    entity = structured_query["entity"]
    filters = structured_query["filters"]

    result = search_table(entity, filters)

    if not result or result["match_count"] == 0:
        print("\nNo matching rows found.")
        exit()

    sql = generate_sql(entity, filters)

    print("\nSuggested SQL:")
    print(sql)

    # Save structured query + SQL
    save_structured_query(structured_query, sql)

    print("\n========== CONTEXT ==========")
    print(f"\nTable: {result['table_name']}")
    print(f"Total Rows: {result['total_rows']}")
    print(f"Match Count: {result['match_count']}")
    print("Matching Rows:")
    for row in result["matching_rows_sample"]:
        print(row)

    # Generate AI Explanation
    explanation = generate_ai_explanation(result, structured_query)

    print("\n========== AI EXPLANATION ==========")
    print(explanation)