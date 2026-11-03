import sqlite3
import os
from app.core.config import settings

conn = sqlite3.connect(settings.db_path)
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cursor.fetchall()]
print("Tables in db:")
for t in tables:
    cursor.execute(f"PRAGMA table_info({t})")
    cols = [c[1] for c in cursor.fetchall()]
    cursor.execute(f"SELECT COUNT(*) FROM {t}")
    count = cursor.fetchone()[0]
    print(f"  {t} ({count} rows): {cols}")

print("\nDocuments in data/:")
for root, dirs, files in os.walk("data"):
    for f in files:
        if f.endswith((".pdf", ".txt", ".md", ".json")):
            print(" ", os.path.join(root, f))
