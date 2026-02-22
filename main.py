# ============================================================
# IMPORTS
# ============================================================

import os
import csv
import json
import torch
import io
import sys
from datetime import datetime
import mysql.connector

from fastapi import FastAPI, Body, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from transformers import AutoTokenizer, AutoModelForCausalLM

from er_layout import generate_layout
from er_svg_builder import build_er_svg


from fetch import run_fetch_process

from quality import analyze_csv_return_metrics



# ============================================================
# CONFIG
# ============================================================

MODEL_PATH = "./model"
CSV_FOLDER = "mysql_exports"
MAX_MATCH_ROWS = 5

QUERY_LOG_FILE = os.path.join(CSV_FOLDER, "query_logs.json")
AI_EXPLANATION_FILE = os.path.join(CSV_FOLDER, "ai_explanations.json")
REPORT_DIR = "reports"

os.makedirs(REPORT_DIR, exist_ok=True)

# ============================================================
# LOAD MODEL ON STARTUP
# ============================================================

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

# ============================================================
# FASTAPI APP
# ============================================================

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# ============================================================
# MYSQL CONNECTION
# ============================================================

db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="Chanmcrt@321",
    database="ai_app"
)
cursor = db.cursor()

global CURRENT_DB_CONFIG

CURRENT_DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "Chanmcrt@321",
    "database": "ai_app"
}



# ============================================================
# AI ENGINE FUNCTIONS (ALL ORIGINAL FUNCTIONS INCLUDED)
# ============================================================

def build_schema_index():
    schema = {}
    for file in os.listdir(CSV_FOLDER):
        if file.endswith(".csv"):
            path = os.path.join(CSV_FOLDER, file)
            with open(path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                schema[file.replace(".csv", "")] = reader.fieldnames
    return schema


def save_structured_query(structured_query, suggested_sql):
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "structured_query": structured_query,
        "suggested_sql": suggested_sql
    }

    logs = []
    if os.path.exists(QUERY_LOG_FILE):
        with open(QUERY_LOG_FILE, "r") as f:
            logs = json.load(f)

    logs.append(entry)

    with open(QUERY_LOG_FILE, "w") as f:
        json.dump(logs, f, indent=4)


def extract_query_structure(user_query, schema_index):

    system_prompt = """
You are a database query parser.

Available tables and columns:
{json.dumps(schema_index, indent=2)}

Return ONLY valid JSON:

{
  "entity": null,
  "filters": [
    {{"column": "", "operator": "", "value": ""}}
  ],
  "keywords": []
}

Allowed operators: =, LIKE, >, <, >=, <=, IS_NULL, IS_NOT_NULL
If entity is not clear, return "entity": null.
If query is general or random, extract important keywords into "keywords".
"""

    system_prompt += "\nAvailable tables and columns:\n"
    system_prompt += json.dumps(schema_index, indent=2)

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


def apply_filters(row, filters):

    for f in filters:
        col = f.get("column")
        op = f.get("operator")
        val = f.get("value", None)

        if not col or col not in row:
            return False

        cell = row[col] if row[col] else ""

        if op == "IS_NULL":
            if cell not in ("", None, "NULL", "null", "N/A"):
                return False
            continue

        if op == "IS_NOT_NULL":
            if cell in ("", None, "NULL", "null", "N/A"):
                return False
            continue

        if val is None:
            continue

        try:
            if op == "=" and str(cell) != str(val):
                return False
            elif op == "LIKE" and str(val).lower() not in str(cell).lower():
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


def search_table(entity, filters):

    file_path = os.path.join(CSV_FOLDER, entity + ".csv")

    if not os.path.exists(file_path):
        print(f"Table {entity} not found.")
        return None

    matches = []
    total_rows = 0

    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        for row in reader:
            total_rows += 1
            if apply_filters(row, filters):
                if len(matches) < MAX_MATCH_ROWS:
                    matches.append(row)

    return {
        "table_name": entity,
        "total_rows": total_rows,
        "match_count": len(matches),
        "matching_rows_sample": matches
    }


def search_all_tables(keywords, filters):

    results = []

    for file in os.listdir(CSV_FOLDER):
        if not file.endswith(".csv"):
            continue

        table_name = file.replace(".csv", "")
        file_path = os.path.join(CSV_FOLDER, file)

        with open(file_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            matches = []
            total_rows = 0

            for row in reader:
                total_rows += 1

                row_text = " ".join([str(v) for v in row.values()])

                keyword_match = all(
                    kw.lower() in row_text.lower()
                    for kw in keywords
                ) if keywords else True

                filter_match = apply_filters(row, filters) if filters else True

                if keyword_match and filter_match:
                    matches.append(row)

            if matches:
                results.append({
                    "table_name": table_name,
                    "total_rows": total_rows,
                    "match_count": len(matches),
                    "matching_rows_sample": matches[:MAX_MATCH_ROWS]
                })

    return results


def generate_sql(entity, filters):
    clauses = []
    for f in filters:
        if f["operator"] == "LIKE":
            clauses.append(f"{f['column']} LIKE '%{f['value']}%'")
        else:
            clauses.append(f"{f['column']} {f['operator']} '{f['value']}'")

    return f"SELECT * FROM {entity} WHERE {' AND '.join(clauses)};"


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

    explanation_lines.append("What Was Searched:")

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
    explanation_lines.append("\nWhat Was Found:")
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
        explanation_lines.append("\nMatching Row Details:")

        for i, row in enumerate(rows, 1):
            explanation_lines.append(f"\nMatch {i}:")
            for key, value in row.items():
                explanation_lines.append(f"- {key}: {value if value else 'Not provided'}")

    # ------------------------------
    # CHECK DUPLICATES
    # ------------------------------
    unique_rows = {tuple(r.items()) for r in rows}

    explanation_lines.append("\nDuplicates:")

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
    explanation_lines.append("\nPotential Issues:")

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

    explanation_lines.append("\nSummary:")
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


# ============================================================
# PAGE ROUTES
# ============================================================

@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    return templates.TemplateResponse("signup.html", {"request": request})


@app.get("/connect", response_class=HTMLResponse)
async def connect_page(request: Request):
    return templates.TemplateResponse("connect.html", {"request": request})


@app.get("/dbconnect", response_class=HTMLResponse)
async def dbconnect_page(request: Request):
    return templates.TemplateResponse("dbconnect.html", {"request": request})


@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

# ============================================================
# AUTH APIs
# ============================================================

@app.post("/signup-api")
async def signup(data: dict = Body(...)):
    cursor.execute(
        "INSERT INTO users (name,email,password) VALUES (%s,%s,%s)",
        (data["name"], data["email"], data["password"])
    )
    db.commit()
    return {"status": "account created"}


@app.post("/login-api")
async def login(data: dict = Body(...)):
    cursor.execute(
        "SELECT id FROM users WHERE email=%s AND password=%s",
        (data["email"], data["password"])
    )
    user = cursor.fetchone()
    return {"status": "success" if user else "invalid"}

# ============================================================
# AI QUERY (USES ALL METHODS)
# ============================================================

@app.post("/ask")
async def ask_ai(data: dict = Body(...)):

    user_query = data.get("query", "").strip()

    if not user_query:
        return {"error": "Empty query provided."}

    old_stdout = sys.stdout
    sys.stdout = buffer = io.StringIO()

    try:
        # ---------------------------------
        # STEP 1: Build schema + extract structure
        # ---------------------------------
        schema_index = build_schema_index()
        structured_query = extract_query_structure(user_query, schema_index)

        if not structured_query:
            return {"error": "Could not interpret query."}

        entity = structured_query.get("entity")
        filters = structured_query.get("filters", []) or []
        keywords = structured_query.get("keywords", []) or []

        # ---------------------------------
        # STEP 2: Decide Search Strategy
        # ---------------------------------

        # Case 1: Entity provided → search single table
        if entity:
            result = search_table(entity, filters)

        # Case 2: No entity, only keywords → global keyword search
        elif not entity and not filters and keywords:
            result = search_all_tables(keywords, [])

        # Case 3: No entity, but filters exist → apply filters to all tables
        elif not entity and filters:
            result = search_all_tables([], filters)

        # Case 4: Nothing meaningful
        else:
            return {"error": "Query not specific enough."}

        # ---------------------------------
        # STEP 3: Validate Results
        # ---------------------------------
        if isinstance(result, list):
            if not result:
                return {"error": "No matching rows found."}
        else:
            if not result:
                return {"error": "No matching rows found."}

        # ---------------------------------
        # STEP 4: Generate SQL (Only for single-table)
        # ---------------------------------
        if entity:
            try:
                sql = generate_sql(entity, filters)
            except:
                sql = "SQL generation failed."
        else:
            sql = "Global search across all tables (no single SQL statement)"

        # ---------------------------------
        # STEP 5: Save structured query (only if entity exists)
        # ---------------------------------
        if entity:
            try:
                save_structured_query(structured_query, sql)
            except:
                pass

        # ---------------------------------
        # STEP 6: Generate Explanation
        # ---------------------------------
        if isinstance(result, list):
            explanation = "Results found in multiple tables:\n\n"

            for table_result in result:
                explanation += (
                    f"Table: {table_result['table_name']}\n"
                    f"Matches: {table_result['match_count']} "
                    f"out of {table_result['total_rows']} rows\n\n"
                )
        else:
            explanation = generate_ai_explanation(result, structured_query)

        # ---------------------------------
        # STEP 7: Return Final Response
        # ---------------------------------
        return {
            "structured_query": structured_query,
            "suggested_sql": sql,
            "result": result,
            "explanation": explanation,
        }

    except Exception as e:
        return {
            "error": "Internal server error",
            "details": str(e)
        }

    finally:
        sys.stdout = old_stdout



def build_er_from_csv():

    entities = {}
    relationships = []

    for file in os.listdir(CSV_FOLDER):
        if file.endswith(".csv"):

            table_name = file.replace(".csv", "")
            path = os.path.join(CSV_FOLDER, file)

            with open(path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                columns = reader.fieldnames

            attrs = []
            for col in columns:
                if col.lower() == "id":
                    attrs.append((col, "PK"))
                else:
                    attrs.append((col, None))

            entities[table_name] = attrs

    # OPTIONAL: Detect Foreign Keys Automatically
    table_names = list(entities.keys())

    for table in table_names:
        for attr, _ in entities[table]:
            if attr.endswith("_id"):
                ref_table = attr.replace("_id", "")
                if ref_table in table_names:
                    relationships.append({
                        "name": f"{table}_{ref_table}_rel",
                        "e1": table,
                        "e2": ref_table,
                        "card1": "N",
                        "card2": "1"
                    })

    positions = generate_layout(entities, relationships)

    svg_filename = os.path.join(REPORT_DIR, "er_diagram.svg")
    build_er_svg(positions, entities, relationships, svg_filename)

    return svg_filename



@app.get("/generate-er")
async def generate_er():
    run_fetch_process(CURRENT_DB_CONFIG)
    svg_path = build_er_from_csv()

    with open(svg_path, "r", encoding="utf-8") as f:
        svg_content = f.read()

    return {
        "svg": svg_content,
        "download_url": "/download-er"
    }




@app.get("/download-er")
async def download_er():
    from fastapi.responses import FileResponse
    return FileResponse(
        os.path.join(REPORT_DIR, "er_diagram.svg"),
        media_type="image/svg+xml",
        filename="er_diagram.svg"
    )


def generate_quality_svg():
    width = 1200
    bar_height = 22
    spacing = 14
    current_y = 80
    left_margin = 60
    bar_start_x = 300
    max_bar_width = 600

    svg_elements = []

    # ===== Title (Modern SVG Icon Instead of Emoji) =====
    svg_elements.append(f'''

        <text x="{width/2}" y="50" text-anchor="middle"
              font-size="28" font-weight="bold"
              fill="#1e293b">
              Database Data Quality Dashboard
        </text>

        <!-- Sub Heading -->
        <text x="{width/2}" y="72" text-anchor="middle"
              font-size="14"
              fill="#64748b">
              It shows how efficiently tables follow ACID properties.
        </text>
    ''')

    current_y = 110

    for file in os.listdir(CSV_FOLDER):
        if not file.endswith(".csv"):
            continue

        table_name = file.replace(".csv", "")
        path = os.path.join(CSV_FOLDER, file)

        metrics = analyze_csv_return_metrics(path)

        section_start_y = current_y - 30

        # ===== Table Card Background =====
        svg_elements.append(f'''
            <rect x="30" y="{section_start_y}"
                  width="{width-60}" height="0"
                  rx="12" ry="12"
                  fill="#ffffff"
                  stroke="#e2e8f0"
                  stroke-width="1"
                  filter="url(#shadow)"
                  id="card-{table_name}" />
        ''')

        # ===== Modern Table SVG Icon (Instead of Folder Emoji) =====
        svg_elements.append(f'''
            <g transform="translate({left_margin - 35}, {current_y - 18}) scale(0.9)">
                <rect x="0" y="0" width="28" height="28" rx="6"
                      fill="#3b82f6"/>
                <line x1="0" y1="9" x2="28" y2="9" stroke="white" stroke-width="2"/>
                <line x1="0" y1="18" x2="28" y2="18" stroke="white" stroke-width="2"/>
                <line x1="9" y1="0" x2="9" y2="28" stroke="white" stroke-width="2"/>
                <line x1="18" y1="0" x2="18" y2="28" stroke="white" stroke-width="2"/>
            </g>
        ''')

        # ===== Table Header =====
        svg_elements.append(f'''
            <text x="{left_margin}" y="{current_y}"
                  font-size="20"
                  font-weight="bold"
                  fill="#0f172a">
                  {table_name}
            </text>
        ''')

        svg_elements.append(f'''
            <text x="{width-200}" y="{current_y}"
                  font-size="14"
                  fill="#64748b">
                  Rows: {metrics["row_count"]}
            </text>
        ''')

        current_y += 40

        for col, data in metrics["columns"].items():
            score = data["quality_score"]
            bar_width = (score / 100) * max_bar_width

            if score >= 80:
                gradient_id = "greenGrad"
            elif score >= 50:
                gradient_id = "yellowGrad"
            else:
                gradient_id = "redGrad"

            # Column Name
            svg_elements.append(f'''
                <text x="{left_margin}" y="{current_y + 15}"
                      font-size="14"
                      fill="#334155">
                      {col}
                </text>
            ''')

            # Background Track
            svg_elements.append(f'''
                <rect x="{bar_start_x}" y="{current_y}"
                      width="{max_bar_width}"
                      height="{bar_height}"
                      rx="10" ry="10"
                      fill="#e2e8f0" />
            ''')

            # Animated Foreground Bar
            svg_elements.append(f'''
                <rect x="{bar_start_x}" y="{current_y}"
                      width="0"
                      height="{bar_height}"
                      rx="10" ry="10"
                      fill="url(#{gradient_id})">
                      <animate attributeName="width"
                               from="0"
                               to="{bar_width}"
                               dur="1s"
                               fill="freeze" />
                </rect>
            ''')

            # Score Text
            svg_elements.append(f'''
                <text x="{bar_start_x + max_bar_width + 20}"
                      y="{current_y + 16}"
                      font-size="13"
                      fill="#1e293b">
                      {score:.1f}%
                </text>
            ''')

            current_y += bar_height + spacing

        current_y += 30

    total_height = current_y + 50

    svg_content = f'''
    <svg viewBox="0 0 {width} {total_height}"
         xmlns="http://www.w3.org/2000/svg"
         style="width:100%; height:auto; font-family:Segoe UI, sans-serif;">

        <defs>
            <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="#f8fafc"/>
                <stop offset="100%" stop-color="#e2e8f0"/>
            </linearGradient>

            <linearGradient id="greenGrad">
                <stop offset="0%" stop-color="#22c55e"/>
                <stop offset="100%" stop-color="#86efac"/>
            </linearGradient>

            <linearGradient id="yellowGrad">
                <stop offset="0%" stop-color="#f59e0b"/>
                <stop offset="100%" stop-color="#fde68a"/>
            </linearGradient>

            <linearGradient id="redGrad">
                <stop offset="0%" stop-color="#ef4444"/>
                <stop offset="100%" stop-color="#fca5a5"/>
            </linearGradient>

            <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
                <feDropShadow dx="0" dy="3" stdDeviation="4"
                              flood-color="#000"
                              flood-opacity="0.08"/>
            </filter>
        </defs>

        <rect width="100%" height="100%" fill="url(#bgGrad)" />

        {"".join(svg_elements)}

    </svg>
    '''

    return svg_content

@app.get("/data-quality")
async def data_quality():
    run_fetch_process(CURRENT_DB_CONFIG)
    svg = generate_quality_svg()

    return {
        "svg": svg
    }


@app.get("/download-quality")
async def download_quality():
    from fastapi.responses import Response
    svg = generate_quality_svg()

    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Content-Disposition": "attachment; filename=data_quality_report.svg"
        }
    )

@app.post("/connect-db")
async def connect_database(data: dict = Body(...)):

    global CURRENT_DB_CONFIG

    CURRENT_DB_CONFIG = {
        "host": data["host"],
        "user": data["user"],
        "password": data["password"],
        "database": data["database"]
    }

    try:
        run_fetch_process(CURRENT_DB_CONFIG)
        return {"status": "success"}
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# ============================================================
# REPORT
# ============================================================

@app.post("/save-report")
async def save_report(data: dict = Body(...)):
    filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    filepath = os.path.join(REPORT_DIR, filename)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(data["content"])

    return {"file": filename}