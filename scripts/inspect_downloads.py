import os
import pandas as pd
from pathlib import Path
import json

dl_dir = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
files = [
    "First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.xlsx",
    "Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Third_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx",
    "Fourth_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.xlsx"
]

for fname in files:
    fpath = dl_dir / fname
    print("=" * 80)
    print(f"FILE: {fname} (Size: {fpath.stat().st_size:,} bytes)")
    xl = pd.ExcelFile(fpath)
    print(f"Sheet names: {xl.sheet_names}")
    for sname in xl.sheet_names:
        df = pd.read_excel(fpath, sheet_name=sname)
        print(f"  Sheet '{sname}': {len(df)} rows x {len(df.columns)} columns")
        print(f"  Columns: {list(df.columns)}")
        print("  Null counts by column:")
        nulls = df.isnull().sum()
        print({col: int(n) for col, n in nulls.items() if n > 0} or "  No nulls")
        print("  Sample first 2 rows:")
        print(json.dumps(df.head(2).astype(str).to_dict(orient="records"), indent=2))
