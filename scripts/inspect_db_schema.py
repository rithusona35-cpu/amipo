import sqlite3

conn = sqlite3.connect("data/database/institution.db")
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = cursor.fetchall()
print("Tables in institution.db:")
for (t,) in tables:
    cursor.execute(f"SELECT count(*) FROM `{t}`")
    cnt = cursor.fetchone()[0]
    cursor.execute(f"PRAGMA table_info(`{t}`)")
    cols = [r[1] for r in cursor.fetchall()]
    print(f"  - {t}: {cnt} rows | cols: {cols}")
