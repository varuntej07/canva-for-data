import duckdb

CSV_PATH = "../Vendor-Payments_2021-23(FY 2022).csv"

COLUMN_DOCS = {
    "Bien": "Biennium — the two-year budget period (e.g. '2021-23')",
    "FY": "Fiscal year (e.g. 2022)",
    "FMonth": "Fiscal month number (01=July through 12=June, WA state fiscal calendar starts July)",
    "Agy": "Agency code — numeric identifier for the state agency",
    "Agency": "Agency name — the full name of the state agency making the payment",
    "Object": "Object code — single-letter spend classification (e.g. E=Goods and Services, N=Grants)",
    "Category": "Spend category — human-readable grouping of spend type",
    "Subobj": "Sub-object code — two-letter sub-classification within an Object",
    "SubCategory": "Spend sub-category — more granular spend type within a Category",
    "Vendor": "Vendor name — the company or individual who received the payment",
    "Amount": "Payment amount in US dollars (can be negative for refunds/corrections)",
}

FISCAL_MONTH_LABELS = {
    "01": "July", "02": "August", "03": "September",
    "04": "October", "05": "November", "06": "December",
    "07": "January", "08": "February", "09": "March",
    "10": "April", "11": "May", "12": "June",
}


def build_schema_context() -> str:
    con = duckdb.connect()

    sample = con.execute(
        f"SELECT * FROM read_csv_auto('{CSV_PATH}') LIMIT 25"
    ).fetchdf()

    categories = con.execute(
        f"SELECT DISTINCT TRIM(Category) AS cat FROM read_csv_auto('{CSV_PATH}') ORDER BY cat"
    ).fetchdf()["cat"].tolist()

    subcategories = con.execute(
        f"SELECT DISTINCT TRIM(SubCategory) AS sc FROM read_csv_auto('{CSV_PATH}') ORDER BY sc"
    ).fetchdf()["sc"].tolist()

    agencies = con.execute(
        f"SELECT DISTINCT TRIM(Agency) AS ag FROM read_csv_auto('{CSV_PATH}') ORDER BY ag"
    ).fetchdf()["ag"].tolist()

    result = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{CSV_PATH}')"
    ).fetchone()
    row_count = result[0] if result else 0

    con.close()

    lines = [
        "You are a data analyst assistant helping non-technical users understand Washington State government vendor payment data.",
        "",
        f"The dataset has {row_count:,} rows of vendor payment records for fiscal year 2022.",
        "The table is called `payments` and has these columns:",
        "",
    ]

    for col, doc in COLUMN_DOCS.items():
        lines.append(f"  - {col}: {doc}")

    lines += [
        "",
        "IMPORTANT — Fiscal month mapping (WA state fiscal year starts in July):",
    ]
    for code, name in FISCAL_MONTH_LABELS.items():
        lines.append(f"  FMonth '{code}' = {name}")

    lines += [
        "",
        "Unique Category values (always TRIM when filtering):",
        "  " + ", ".join(f"'{c}'" for c in categories),
        "",
        "Unique SubCategory values (always TRIM when filtering):",
        "  " + ", ".join(f"'{s}'" for s in subcategories),
        "",
        f"There are {len(agencies)} unique agencies. Examples:",
        "  " + ", ".join(f"'{a}'" for a in agencies[:20]),
        "",
        "Sample rows:",
        sample.to_string(index=False),
        "",
        "SQL RULES:",
        "1. Always use: FROM payments",
        "2. Always TRIM() string columns before filtering or grouping: TRIM(Agency), TRIM(Category), TRIM(Vendor), etc.",
        "3. Use ILIKE for case-insensitive text matching: WHERE TRIM(Agency) ILIKE '%health%'",
        "4. Amount can be negative (refunds). Use SUM(Amount) for net spend.",
        "5. To get top N results, use ORDER BY ... DESC LIMIT N",
        "6. Always alias computed columns: SUM(Amount) AS total_amount",
        "7. Return only valid DuckDB SQL. No markdown fences, no explanation — just the SQL statement.",
        "8. If the user asks for trends by month, use FMonth and remember the fiscal calendar mapping above.",
    ]

    return "\n".join(lines)
