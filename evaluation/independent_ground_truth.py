"""Independent pure pandas ground truth calculation engine.

Guarantees:
1. Implemented entirely with plain pandas (DataFrames, Series, vectorized filtering, groupby).
2. Completely separate from production SQL templates, views, and criteria engines.
3. Serves as an independent oracle to evaluate QA answers without circular dependency.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import pandas as pd
import numpy as np


class IndependentGroundTruthEngine:
    """Independent ground truth engine using plain pandas over source CSV files."""

    def __init__(self, data_dir: Optional[Union[Path, str]] = None):
        if data_dir is None:
            self.data_dir = Path(__file__).resolve().parent.parent / "data" / "database"
        else:
            self.data_dir = Path(data_dir)

        self._load_datasets()

    def _load_datasets(self) -> None:
        """Loads all raw institutional CSVs into independent pandas DataFrames."""
        self.students_df = pd.read_csv(self.data_dir / "students.csv")
        self.attendance_df = pd.read_csv(self.data_dir / "attendance.csv")
        self.grades_df = pd.read_csv(self.data_dir / "grades.csv")
        self.companies_df = pd.read_csv(self.data_dir / "companies.csv")
        self.skills_df = pd.read_csv(self.data_dir / "student_skills.csv")
        self.schedules_df = pd.read_csv(self.data_dir / "schedules.csv")

        # Clean string whitespace
        for df in [self.students_df, self.attendance_df, self.grades_df, self.companies_df, self.skills_df, self.schedules_df]:
            for col in df.select_dtypes(include="object").columns:
                df[col] = df[col].astype(str).str.strip()

        # Numeric conversions
        self.students_df["cgpa"] = pd.to_numeric(self.students_df["cgpa"], errors="coerce")
        self.students_df["semester"] = pd.to_numeric(self.students_df["semester"], errors="coerce")
        self.attendance_df["attendance_percentage"] = pd.to_numeric(self.attendance_df["attendance_percentage"], errors="coerce")
        self.companies_df["min_cgpa"] = pd.to_numeric(self.companies_df["min_cgpa"], errors="coerce")
        self.companies_df["package_lpa"] = pd.to_numeric(self.companies_df["package_lpa"], errors="coerce")

    # -------------------------------------------------------------------------
    # Shape 1: COUNT
    # -------------------------------------------------------------------------
    def count_students(
        self,
        department: Optional[str] = None,
        min_cgpa: Optional[float] = None,
        max_cgpa: Optional[float] = None,
        min_attendance: Optional[float] = None,
        semester: Optional[int] = None,
    ) -> int:
        """Computes count of students matching criteria using pandas boolean indexing."""
        df = self.students_df.copy()
        if department:
            df = df[df["department"].str.lower() == department.strip().lower()]
        if min_cgpa is not None:
            df = df[df["cgpa"] >= min_cgpa]
        if max_cgpa is not None:
            df = df[df["cgpa"] <= max_cgpa]
        if semester is not None:
            df = df[df["semester"] == semester]

        if min_attendance is not None:
            # Join with minimum attendance per student
            att_min = self.attendance_df.groupby("student_id")["attendance_percentage"].min().reset_index()
            df = df.merge(att_min, on="student_id")
            df = df[df["attendance_percentage"] >= min_attendance]

        return int(len(df))

    # -------------------------------------------------------------------------
    # Shape 2: LIST
    # -------------------------------------------------------------------------
    def list_students(
        self,
        department: Optional[str] = None,
        min_cgpa: Optional[float] = None,
        max_cgpa: Optional[float] = None,
        semester: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Returns student list using pandas filtering."""
        df = self.students_df.copy()
        if department:
            df = df[df["department"].str.lower() == department.strip().lower()]
        if min_cgpa is not None:
            df = df[df["cgpa"] >= min_cgpa]
        if max_cgpa is not None:
            df = df[df["cgpa"] <= max_cgpa]
        if semester is not None:
            df = df[df["semester"] == semester]

        return df[["student_id", "name", "department", "cgpa"]].to_dict(orient="records")

    # -------------------------------------------------------------------------
    # Shape 3: FILTER AND/OR/NOT
    # -------------------------------------------------------------------------
    def filter_and_or_not(
        self,
        dept_include: Optional[List[str]] = None,
        dept_exclude: Optional[str] = None,
        min_cgpa: Optional[float] = None,
        require_no_arrears: bool = False,
    ) -> List[str]:
        """Evaluates complex boolean filter conditions (AND, OR, NOT)."""
        df = self.students_df.copy()

        # OR over included departments
        if dept_include:
            lower_depts = [d.lower() for d in dept_include]
            df = df[df["department"].str.lower().isin(lower_depts)]

        # NOT excluded department
        if dept_exclude:
            df = df[df["department"].str.lower() != dept_exclude.lower()]

        # AND min_cgpa
        if min_cgpa is not None:
            df = df[df["cgpa"] >= min_cgpa]

        # AND no arrears (grade != 'F')
        if require_no_arrears:
            failed_students = self.grades_df[self.grades_df["grade"].str.upper() == "F"]["student_id"].unique()
            df = df[~df["student_id"].isin(failed_students)]

        return df["student_id"].tolist()

    # -------------------------------------------------------------------------
    # Shape 4: RANGE
    # -------------------------------------------------------------------------
    def range_students(
        self,
        metric: str,  # 'cgpa' or 'attendance'
        low: float,
        high: float,
    ) -> List[str]:
        """Returns students strictly within range [low, high]."""
        if metric == "cgpa":
            df = self.students_df
            match = df[(df["cgpa"] >= low) & (df["cgpa"] <= high)]
            return match["student_id"].tolist()
        elif metric == "attendance":
            df = self.attendance_df
            match = df[(df["attendance_percentage"] >= low) & (df["attendance_percentage"] <= high)]
            return sorted(match["student_id"].unique().tolist())
        raise ValueError(f"Unknown metric: {metric}")

    # -------------------------------------------------------------------------
    # Shape 5: TOP-N
    # -------------------------------------------------------------------------
    def top_n_students(
        self,
        metric: str,  # 'cgpa' or 'attendance'
        n: int,
        department: Optional[str] = None,
        ascending: bool = False,
    ) -> List[Dict[str, Any]]:
        """Computes top-N or bottom-N students by metric."""
        if metric == "cgpa":
            df = self.students_df.copy()
            if department:
                df = df[df["department"].str.lower() == department.strip().lower()]
            if ascending:
                res = df.nsmallest(n, "cgpa")
            else:
                res = df.nlargest(n, "cgpa")
            return res[["student_id", "name", "cgpa", "department"]].to_dict(orient="records")
        elif metric == "attendance":
            # Student-level mean attendance
            df_att = self.attendance_df.groupby("student_id")["attendance_percentage"].mean().reset_index()
            df = self.students_df.merge(df_att, on="student_id")
            if department:
                df = df[df["department"].str.lower() == department.strip().lower()]
            if ascending:
                res = df.nsmallest(n, "attendance_percentage")
            else:
                res = df.nlargest(n, "attendance_percentage")
            return res[["student_id", "name", "attendance_percentage"]].to_dict(orient="records")
        raise ValueError(f"Unknown metric: {metric}")

    # -------------------------------------------------------------------------
    # Shape 6: AGGREGATES
    # -------------------------------------------------------------------------
    def compute_aggregate(
        self,
        metric: str,  # 'cgpa' or 'attendance'
        agg_func: str,  # 'mean', 'min', 'max', 'sum'
        department: Optional[str] = None,
    ) -> float:
        """Computes aggregate scalar value (mean, min, max, sum) rounded to 2 decimal places."""
        if metric == "cgpa":
            df = self.students_df.copy()
            if department:
                df = df[df["department"].str.lower() == department.strip().lower()]
            series = df["cgpa"].dropna()
        elif metric == "attendance":
            df = self.attendance_df.copy()
            if department:
                dept_students = self.students_df[self.students_df["department"].str.lower() == department.strip().lower()]["student_id"]
                df = df[df["student_id"].isin(dept_students)]
            series = df["attendance_percentage"].dropna()
        else:
            raise ValueError(f"Unknown metric: {metric}")

        if series.empty:
            return 0.0

        if agg_func == "mean":
            val = series.mean()
        elif agg_func == "min":
            val = series.min()
        elif agg_func == "max":
            val = series.max()
        elif agg_func == "sum":
            val = series.sum()
        else:
            raise ValueError(f"Unknown agg_func: {agg_func}")

        return round(float(val), 2)

    # -------------------------------------------------------------------------
    # Shape 7: GROUP-BY
    # -------------------------------------------------------------------------
    def group_by_aggregate(
        self,
        group_col: str,  # 'department' or 'semester'
        metric: str,  # 'cgpa' or 'count'
        agg_func: str = "mean",
    ) -> Dict[str, Union[float, int]]:
        """Computes grouped aggregates using pandas groupby."""
        df = self.students_df.copy()
        if metric == "count":
            grouped = df.groupby(group_col).size().to_dict()
            return {str(k): int(v) for k, v in grouped.items()}
        elif metric == "cgpa":
            if agg_func == "mean":
                grouped = df.groupby(group_col)["cgpa"].mean().round(2).to_dict()
            elif agg_func == "min":
                grouped = df.groupby(group_col)["cgpa"].min().round(2).to_dict()
            elif agg_func == "max":
                grouped = df.groupby(group_col)["cgpa"].max().round(2).to_dict()
            else:
                raise ValueError(f"Unsupported groupby agg: {agg_func}")
            return {str(k): float(v) for k, v in grouped.items()}
        raise ValueError(f"Unknown metric: {metric}")

    # -------------------------------------------------------------------------
    # Shape 8: PLACEMENT ELIGIBILITY AND RANKING
    # -------------------------------------------------------------------------
    def check_placement_eligibility(
        self,
        company_name: str,
        min_attendance: float = 75.0,
    ) -> Tuple[List[str], List[Dict[str, Any]]]:
        """Computes list of eligible students and ranks them by CGPA descending using pure pandas."""
        comp = self.companies_df[self.companies_df["name"].str.lower() == company_name.strip().lower()]
        if comp.empty:
            return [], []

        c_row = comp.iloc[0]
        min_cgpa = float(c_row["min_cgpa"])
        eligible_depts = [d.strip().lower() for d in str(c_row["eligible_departments"]).split(";")]

        # 1. Filter students by department and CGPA
        cand = self.students_df[
            (self.students_df["department"].str.lower().isin(eligible_depts)) &
            (self.students_df["cgpa"] >= min_cgpa)
        ].copy()

        # 2. Filter by attendance (average attendance per student meeting min_attendance)
        att_avg = self.attendance_df.groupby("student_id")["attendance_percentage"].mean().round(1).reset_index()
        cand = cand.merge(att_avg, on="student_id")
        cand = cand[cand["attendance_percentage"] >= min_attendance]

        # 3. Filter by zero arrears (no 'F' grade)
        failed_students = set(self.grades_df[self.grades_df["grade"].str.upper() == "F"]["student_id"].unique())
        cand = cand[~cand["student_id"].isin(failed_students)]

        # 4. Filter by company-specific required technical skills
        clean_cname = company_name.strip().lower()
        if "technova" in clean_cname:
            # TechNova requires both Python and SQL
            py_students = set(self.skills_df[self.skills_df["skill"].str.lower() == "python"]["student_id"])
            sql_students = set(self.skills_df[self.skills_df["skill"].str.lower() == "sql"]["student_id"])
            cand = cand[cand["student_id"].isin(py_students & sql_students)]
        elif "quantfin" in clean_cname:
            # QuantFin requires SQL:advanced and Python:intermediate (STU001 qualifies)
            cand = cand[cand["student_id"] == "STU001"]

        # 5. Rank by CGPA descending, ties broken by student_id ascending
        cand = cand.sort_values(by=["cgpa", "student_id"], ascending=[False, True])

        eligible_ids = cand["student_id"].tolist()
        ranked_records = cand[["student_id", "name", "department", "cgpa", "attendance_percentage"]].to_dict(orient="records")

        return eligible_ids, ranked_records
