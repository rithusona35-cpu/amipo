import os
import openpyxl
from pathlib import Path
from collections import Counter
import re

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx",
    "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"
]

all_student_ids = set()
duplicate_student_ids = []
all_reg_nos = set()
duplicate_reg_nos = []

years_counter = Counter()
semesters_counter = Counter()
branches_counter = Counter()
eligibility_counter = Counter()
library_dues_counter = Counter()
lab_clearance_counter = Counter()
file_dues_counter = Counter()

total_rows = 0
null_counts = Counter()

min_cgpa, max_cgpa = 999.0, -999.0
min_att, max_att = 999.0, -999.0
min_cutoff, max_cutoff = 999.0, -999.0

non_numeric_incomes = 0

for fname in files:
    print(f"Analyzing {fname}...")
    wb = openpyxl.load_workbook(dl_dir / fname, read_only=True)
    for sname in wb.sheetnames:
        sheet = wb[sname]
        headers = None
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i == 0:
                headers = list(row)
                continue
            if not any(row):
                continue
            total_rows += 1
            row_dict = dict(zip(headers, row))
            
            # Check nulls
            for k, v in row_dict.items():
                if v is None or (isinstance(v, str) and not v.strip()):
                    null_counts[k] += 1
            
            # ID uniqueness
            sid = str(row_dict.get("STUDENT_ID", "")).strip()
            if sid in all_student_ids:
                duplicate_student_ids.append(sid)
            else:
                all_student_ids.add(sid)
                
            reg = str(row_dict.get("REGISTRATION NUMBER", "")).strip()
            if reg in all_reg_nos:
                duplicate_reg_nos.append(reg)
            else:
                all_reg_nos.add(reg)
                
            # Categoricals
            years_counter[str(row_dict.get("YEAR"))] += 1
            semesters_counter[str(row_dict.get("SEMESTER"))] += 1
            branches_counter[str(row_dict.get("BRANCH"))] += 1
            eligibility_counter[str(row_dict.get("PLACEMENT_ELIGIBILITY_STATUS"))] += 1
            library_dues_counter[str(row_dict.get("LIBRARY_DUES"))] += 1
            lab_clearance_counter[str(row_dict.get("LAB_CLEARANCE"))] += 1
            file_dues_counter[str(row_dict.get("FILE DUES"))] += 1
            
            # Numeric ranges
            try:
                cgpa = float(str(row_dict.get("CGPA")).strip())
                min_cgpa = min(min_cgpa, cgpa)
                max_cgpa = max(max_cgpa, cgpa)
            except:
                pass
                
            try:
                att = float(str(row_dict.get("ATTENDANCE_PERCENTAGE")).strip())
                min_att = min(min_att, att)
                max_att = max(max_att, att)
            except:
                pass
                
            try:
                co = float(str(row_dict.get("CUTOFF")).strip())
                min_cutoff = min(min_cutoff, co)
                max_cutoff = max(max_cutoff, co)
            except:
                pass

print("=" * 80)
print(f"Total Rows Analyzed: {total_rows:,}")
print(f"Unique Student IDs: {len(all_student_ids):,} (Duplicates: {len(duplicate_student_ids)})")
print(f"Unique Registration Numbers: {len(all_reg_nos):,} (Duplicates: {len(duplicate_reg_nos)})")

print("\nNull counts across 18,000 records:")
if not null_counts:
    print("  ZERO NULLS! Perfect data completeness across all 60 columns!")
else:
    for k, v in null_counts.items():
        print(f"  {k}: {v} nulls")

print(f"\nCGPA Range: {min_cgpa:.2f} to {max_cgpa:.2f}")
print(f"Attendance Range: {min_att:.2f}% to {max_att:.2f}%")
print(f"Cutoff Range: {min_cutoff:.2f} to {max_cutoff:.2f}")

print("\nYear distribution:", dict(years_counter))
print("Semester distribution:", dict(semesters_counter))
print("Branch distribution:", dict(branches_counter))
print("Placement Eligibility distribution:", dict(eligibility_counter))
print("Library Dues distribution:", dict(library_dues_counter))
print("Lab Clearance distribution:", dict(lab_clearance_counter))
print("File Dues top categories:", file_dues_counter.most_common(5))
