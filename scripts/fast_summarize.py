import os
import openpyxl
from pathlib import Path

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx",
    "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"
]

grand_total = 0
for fname in files:
    fpath = dl_dir / fname
    wb = openpyxl.load_workbook(fpath, read_only=True)
    file_total = 0
    print("=" * 70)
    print(f"FILE: {fname}")
    for sheet_name in wb.sheetnames:
        sheet = wb[sheet_name]
        # count rows with data
        row_count = 0
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i > 0 and any(row):
                row_count += 1
        file_total += row_count
        print(f"  {sheet_name:12}: {row_count:5} students")
    print(f"--> File Total: {file_total:,} students")
    grand_total += file_total

print("\n" + "=" * 70)
print(f"GRAND TOTAL STUDENTS ACROSS ALL 4 YEARS: {grand_total:,}")
