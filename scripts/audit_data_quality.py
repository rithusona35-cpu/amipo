import os
import openpyxl
from pathlib import Path
from collections import Counter
import re

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    ("Year 1", "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx"),
    ("Year 2", "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"),
    ("Year 3", "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"),
    ("Year 4", "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx")
]

all_student_ids = set()
all_reg_nos = set()
total_rows = 0

report = {}

for label, fname in files:
    path = dl_dir / fname
    wb = openpyxl.load_workbook(path, read_only=True)
    sheet = wb[wb.sheetnames[0]]
    
    headers = None
    row_count = 0
    null_counts = Counter()
    sample_issues = []
    
    for i, row in enumerate(sheet.iter_rows(values_only=True)):
        if i == 0:
            headers = list(row)
            continue
        row_count += 1
        d = dict(zip(headers, row))
        
        # Check student ID uniqueness
        sid = str(d.get("STUDENT_ID", "")).strip()
        if sid in all_student_ids:
            sample_issues.append(f"Duplicate student_id: {sid}")
        all_student_ids.add(sid)
        
        # Check registration number
        reg = str(d.get("REGISTRATION NUMBER", "")).strip()
        if reg:
            all_reg_nos.add(reg)
            
        # Check nulls
        for k, v in d.items():
            if v is None or (isinstance(v, str) and v.strip() == ""):
                null_counts[k] += 1
                
        # Check father income format
        fi = d.get("FATHER INCOME")
        if fi and isinstance(fi, str) and "," in fi:
            pass # We know it has commas
            
    report[label] = {
        "file": fname,
        "rows": row_count,
        "columns": len(headers),
        "columns_with_nulls": {k: v for k, v in null_counts.items() if v > 0},
        "issues": sample_issues[:5]
    }
    total_rows += row_count

print(f"Total rows scanned: {total_rows}")
print(f"Unique student IDs: {len(all_student_ids)}")
print(f"Unique registration numbers: {len(all_reg_nos)}")
for k, v in report.items():
    print(f"\n[{k}] {v['file']}: {v['rows']} rows, {v['columns']} cols")
    if v["columns_with_nulls"]:
        print(f"  Columns with nulls: {v['columns_with_nulls']}")
    else:
        print("  Zero null values! Complete 100% density.")
    if v["issues"]:
        print(f"  Issues: {v['issues']}")
    else:
        print("  Zero duplicate student IDs!")
