import os
import pandas as pd
from pathlib import Path

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx",
    "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"
]

summary = []
for fname in files:
    fpath = dl_dir / fname
    xl = pd.ExcelFile(fpath)
    file_rows = 0
    sheet_info = {}
    for sname in xl.sheet_names:
        df = pd.read_excel(fpath, sheet_name=sname)
        cnt = len(df)
        file_rows += cnt
        sheet_info[sname] = cnt
    summary.append({
        "file": fname,
        "total_rows": file_rows,
        "sheet_count": len(xl.sheet_names),
        "sheets": sheet_info
    })

print("SUMMARY OF ALL 4 FILES:")
for s in summary:
    print(f"\n{s['file']}: Total Rows = {s['total_rows']:,}")
    for k, v in s['sheets'].items():
        print(f"  - {k}: {v:,}")

total_all = sum(s['total_rows'] for s in summary)
print(f"\nGRAND TOTAL STUDENTS ACROSS ALL 4 YEARS: {total_all:,}")
