"""
Project 01: ETL with Python + SQL Server
Acquiring and processing information on world's largest banks

Tasks
  1. Logging function
  2. Extraction of data
  3. Transformation of data
  4. Loading to CSV
  5. Loading to Database (SQL Server)
  6. Function to run queries on Database
  7. Verify log entries

Setup:  pip install -r requirements.txt
        (and install "ODBC Driver 17/18 for SQL Server" on Windows)
"""

import os
import re
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import pyodbc
import requests
from bs4 import BeautifulSoup

# =====================  CONFIGURATION (sirf yahan change karein)  =====================
SERVER = r"localhost\SQLEXPRESS"   # SSMS login screen par jo "Server name" hai wohi likhein
DATABASE = "Banks"                 # script khud bana legi agar na ho

AUTH = "windows"                   # "windows"  ya  "sql"
SQL_USER = "sa"                    # sirf AUTH = "sql" par use hota hai
SQL_PASSWORD = "your_password"     # sirf AUTH = "sql" par use hota hai
# =======================================================================================

DATA_URL = ("https://web.archive.org/web/20230908091635/"
            "https://en.wikipedia.org/wiki/List_of_largest_banks")
EXCHANGE_RATE_URL = ("https://cf-courses-data.s3.us.cloud-object-storage.appdomain.cloud/"
                     "IBMSkillsNetwork-PY0221EN-Coursera/labs/v2/exchange_rate.csv")

TABLE_ATTRIBS = ["Name", "MC_USD_Billion"]
TABLE_NAME = "Largest_banks"
RATE_CSV = "input/exchange_rate.csv"
CSV_PATH = "output/Largest_banks_data.csv"
LOG_FILE = "logs/code_log.txt"
HEADERS = {"User-Agent": "Mozilla/5.0 (ETL student project)"}

for folder in ("input", "output", "logs"):
    os.makedirs(folder, exist_ok=True)


# ------------------------- Task 1: Logging -------------------------
def log_progress(message):
    timestamp = datetime.now().strftime("%Y-%h-%d-%H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{timestamp} : {message}\n")


# ------------------------- Task 2: Extract -------------------------
def extract(url, table_attribs):
    resp = requests.get(url, headers=HEADERS, timeout=90)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    # market-cap wala table dhoondhein (header mein "market cap" likha hota hai)
    target = None
    for table in soup.find_all("table"):
        header = table.get_text(" ", strip=True)[:200].lower()
        if "market cap" in header:
            target = table
            break
    if target is None:
        raise RuntimeError("Market cap wala table page par nahi mila.")

    rows = []
    for tr in target.find_all("tr"):
        cols = tr.find_all("td")
        if len(cols) < 3:
            continue
        links = [a.get_text(strip=True) for a in cols[1].find_all("a")
                 if a.get_text(strip=True)]
        name = links[-1] if links else cols[1].get_text(strip=True)
        match = re.search(r"[\d,]+\.?\d*", cols[2].get_text(strip=True))
        if not match:
            continue
        rows.append({table_attribs[0]: name,
                     table_attribs[1]: float(match.group().replace(",", ""))})

    if not rows:
        raise RuntimeError("Table mila lekin koi row extract nahi hui.")
    return pd.DataFrame(rows, columns=table_attribs)


# ------------------------- Task 3: Transform -------------------------
def get_exchange_rates():
    if not os.path.exists(RATE_CSV):
        r = requests.get(EXCHANGE_RATE_URL, headers=HEADERS, timeout=60)
        r.raise_for_status()
        with open(RATE_CSV, "wb") as f:
            f.write(r.content)
    return pd.read_csv(RATE_CSV)       # columns: Currency, Rate


def transform(df):
    rates = get_exchange_rates()
    rate = dict(zip(rates["Currency"], rates["Rate"]))
    df["MC_GBP_Billion"] = np.round(df["MC_USD_Billion"] * rate["GBP"], 2)
    df["MC_EUR_Billion"] = np.round(df["MC_USD_Billion"] * rate["EUR"], 2)
    df["MC_INR_Billion"] = np.round(df["MC_USD_Billion"] * rate["INR"], 2)
    return df


# ------------------------- Task 4: Load to CSV -------------------------
def load_to_csv(df, output_path):
    df.to_csv(output_path, index=False)


# ------------------------- Task 5: Load to SQL Server -------------------------
def pick_driver():
    found = [d for d in pyodbc.drivers() if "SQL Server" in d]
    if not found:
        raise RuntimeError(
            "Koi SQL Server ODBC driver install nahi hai. "
            "'ODBC Driver 17 for SQL Server' Microsoft se download karke install karein.")
    preferred = [d for d in found if d.startswith("ODBC Driver")]
    return sorted(preferred)[-1] if preferred else found[0]


def get_connection(database=DATABASE):
    auth = ("Trusted_Connection=yes;" if AUTH == "windows"
            else f"UID={SQL_USER};PWD={SQL_PASSWORD};")
    conn_str = (f"DRIVER={{{pick_driver()}}};SERVER={SERVER};DATABASE={database};"
                f"{auth}TrustServerCertificate=yes;")
    return pyodbc.connect(conn_str, autocommit=True, timeout=15)


def create_database_if_missing():
    conn = get_connection("master")
    conn.cursor().execute(f"IF DB_ID('{DATABASE}') IS NULL CREATE DATABASE [{DATABASE}]")
    conn.close()


def load_to_db(df, table_name):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"IF OBJECT_ID('{table_name}', 'U') IS NOT NULL DROP TABLE {table_name}")
    cur.execute(f"""
        CREATE TABLE {table_name} (
            Name           NVARCHAR(200),
            MC_USD_Billion DECIMAL(12,2),
            MC_GBP_Billion DECIMAL(12,2),
            MC_EUR_Billion DECIMAL(12,2),
            MC_INR_Billion DECIMAL(14,2)
        )""")
    rows = [(str(n), float(a), float(b), float(c), float(d)) for n, a, b, c, d in
            df[["Name", "MC_USD_Billion", "MC_GBP_Billion",
                "MC_EUR_Billion", "MC_INR_Billion"]].itertuples(index=False)]
    cur.executemany(f"INSERT INTO {table_name} VALUES (?,?,?,?,?)", rows)
    conn.close()


# ------------------------- Task 6: Run queries -------------------------
def run_query(query):
    print("\n" + query)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(query)
    cols = [c[0] for c in cur.description]
    print(pd.DataFrame([list(r) for r in cur.fetchall()], columns=cols).to_string(index=False))
    conn.close()


# ------------------------- Main ETL flow -------------------------
def main():
    log_progress("Preliminaries complete. Initiating ETL process")

    df = extract(DATA_URL, TABLE_ATTRIBS)
    log_progress("Data extraction complete. Initiating Transformation process")

    df = transform(df)
    log_progress("Data transformation complete. Initiating Loading process")

    load_to_csv(df, CSV_PATH)
    log_progress("Data saved to CSV file")

    create_database_if_missing()
    log_progress("SQL Server connection initiated")

    load_to_db(df, TABLE_NAME)
    log_progress("Data loaded to Database as a table, Executing queries")

    run_query(f"SELECT * FROM {TABLE_NAME}")
    run_query(f"SELECT AVG(MC_GBP_Billion) AS Average_MC_GBP_Billion FROM {TABLE_NAME}")
    run_query(f"SELECT TOP 5 Name FROM {TABLE_NAME}")
    log_progress("Process Complete")


if __name__ == "__main__":
    try:
        main()
    except pyodbc.Error as e:
        log_progress(f"SQL Server error: {e}")
        print("\nSQL SERVER ERROR: SERVER ka naam / login / driver check karein.\n", e)
        sys.exit(1)
    except Exception as e:
        log_progress(f"ERROR: {e}")
        print("\nERROR:", e)
        sys.exit(1)

    # ------------------------- Task 7: Verify log entries -------------------------
    print("\n--- logs/code_log.txt ---")
    with open(LOG_FILE, encoding="utf-8") as f:
        print(f.read())
