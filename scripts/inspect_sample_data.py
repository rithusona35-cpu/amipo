import os
import openpyxl
from pathlib import Path
import json

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx",
    "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"
]

wb = openpyxl.load_workbook(dl_dir / files[0], read_only=True)
sheet = wb[wb.sheetnames[0]]
headers = None
sample_rows = []
for i, row in enumerate(sheet.iter_rows(values_only=True)):
    if i == 0:
        headers = list(row)
    elif i <= 3:
        sample_rows.append(dict(zip(headers, row)))
    else:
        break

print("Headers (60 columns):")
for idx, h in enumerate(headers, 1):
    print(f"  {idx:2d}. {h}")

print("\nSample Row 1:")
for k, v in sample_rows[0].items():
    print(f"  {k}: {repr(v)} (type: {type(v).__name__})")
