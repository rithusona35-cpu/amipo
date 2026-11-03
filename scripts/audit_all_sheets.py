import os
import openpyxl
from pathlib import Path
from collections import Counter
import re
from datetime import datetime

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    ("Year 1", "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx"),
    ("Year 2", "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"),
    ("Year 3", "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"),
    ("Year 4", "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx")
]

total_rows = 0
all_student_ids = set()
dept_counts = Counter()
year_counts = Counter()
income_with_commas = 0
dates_dot_format = 0

for y_label, fname in files:
    fpath = dl_dir / fname
    wb = openpyxl.load_workbook(fpath, read_only=True)
    file_rows = 0
    for sname in wb.sheetnames:
        sheet = wb[sname]
        headers = None
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i == 0:
                headers = list(row)
                continue
            if row[0] is None:
                continue
            file_rows += 1
            total_rows += 1
            d = dict(zip(headers, row))
            sid = str(d.get("STUDENT_ID", "")).strip()
            all_student_ids.add(sid)
            dept = d.get("DEPARTMENT", sname)
            dept_counts[dept] += 1
            year_val = d.get("YEAR")
            year_counts[year_val] += 1
            
            fi = str(d.get("FATHER INCOME", ""))
            if "," in fi:
                income_with_commas += 1
            dob = str(d.get("DOB", ""))
            if re.match(r"^\d{2}\.\d{2}\.\d{4}$", dob):
                dates_dot_format += 1
                
    print(f"[{y_label}] {fname}: {file_rows} students across {len(wb.sheetnames)} sheets")

print("\n--- Summary ---")
print(f"Total students across all files: {total_rows}")
print(f"Unique student IDs: {len(all_student_ids)}")
print(f"Students with comma-formatted incomes: {income_with_commas}")
print(f"Students with DD.MM.YYYY dot-formatted dates: {dates_dot_format}")
print("\nBy Department:")
for d, cnt in dept_counts.most_common():
    print(f"  {d}: {cnt}")
print("\nBy Year:")
for y, cnt in year_counts.most_common():
    print(f"  {y}: {cnt}")
