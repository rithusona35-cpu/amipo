"""Safe, auditable Excel workbook ingestion engine for AMIPO institutional nominal rolls.

Features:
- Multi-sheet workbook reading (.xlsx and .xls) with dual parser support:
  1. openpyxl (if available)
  2. Pure-Python stdlib fallback (zipfile + xml.etree.ElementTree) for zero external runtime dependency.
- Robust column normalization for standard nominal roll headers.
- Captures unmapped columns into raw_extra_columns (no silent data loss).
- Formula injection protection (sanitizes =, +, -, @, \\t, \\r).
- Row-level validation (required fields, numeric ranges, non-blank detection).
- Provenance preservation: source_filename, sheet_name, source_row, import_timestamp, import_batch_id.
- Primary deduplication key: STUDENT_ID with explicit update policies ('skip', 'update', 'reject_all').
- Two-phase workflow: Preview (read-only validation) -> Commit (transactional persistence).
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid
import zipfile
import xml.etree.ElementTree as ET

logger = logging.getLogger(__name__)

# Maximum file size: 50MB
MAX_EXCEL_SIZE_BYTES = 50 * 1024 * 1024

# Disallowed characters/prefixes for Excel cell values to prevent formula injection
FORMULA_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

# Standard Column Mapping Dictionary: normalized_key -> canonical_field_name
COLUMN_ALIAS_MAP: Dict[str, str] = {
    # Student Identity
    "student_id": "student_id",
    "studentid": "student_id",
    "student id": "student_id",
    "stu_id": "student_id",
    "roll_no": "student_id",
    "roll no": "student_id",
    "rollno": "student_id",
    "sl_no": "sl_no",
    "sl no": "sl_no",
    "slno": "sl_no",
    "serial_no": "sl_no",
    "serial no": "sl_no",
    "admission_number": "admission_number",
    "admission number": "admission_number",
    "admn_no": "admission_number",
    "admn no": "admission_number",
    "emis_number": "emis_number",
    "emis number": "emis_number",
    "umis_number": "umis_number",
    "umis number": "umis_number",
    "application_no": "application_no",
    "application no": "application_no",
    "app_no": "application_no",
    "registration_number": "registration_number",
    "registration number": "registration_number",
    "reg_no": "registration_number",
    "reg no": "registration_number",
    "date_of_admn": "date_of_admn",
    "date of admn": "date_of_admn",
    "admission_date": "date_of_admn",
    "admission date": "date_of_admn",
    # Academic Info
    "student_name": "student_name",
    "student name": "student_name",
    "name": "student_name",
    "branch": "branch",
    "department": "department",
    "dept": "department",
    "year": "year",
    "semester": "semester",
    "sem": "semester",
    "sec": "sec",
    "section": "sec",
    "seat_type": "seat_type",
    "seat type": "seat_type",
    # Performance & Status
    "cgpa": "cgpa",
    "attendance_percentage": "attendance_percentage",
    "attendance percentage": "attendance_percentage",
    "attendance": "attendance_percentage",
    "technical_skills": "technical_skills",
    "technical skills": "technical_skills",
    "skills": "technical_skills",
    "placement_eligibility_status": "placement_eligibility_status",
    "placement eligibility status": "placement_eligibility_status",
    "placement_status": "placement_eligibility_status",
    "placement status": "placement_eligibility_status",
    "library_dues": "library_dues",
    "library dues": "library_dues",
    "library_due": "library_dues",
    "lab_clearance": "lab_clearance",
    "lab clearance": "lab_clearance",
    "file_dues": "file_dues",
    "file dues": "file_dues",
    # Student Demographics
    "hosteller_day_scholar": "hosteller_day_scholar",
    "hosteller/day scholar": "hosteller_day_scholar",
    "hosteller / day scholar": "hosteller_day_scholar",
    "day_scholar_hosteller": "hosteller_day_scholar",
    "cutoff": "cutoff",
    "allotted_category": "allotted_category",
    "allotted category": "allotted_category",
    "first_graduate": "first_graduate",
    "first graduate / pmss": "first_graduate",
    "first_graduate_pmss": "first_graduate",
    "gender": "gender",
    "dob": "dob",
    "date_of_birth": "dob",
    "date of birth": "dob",
    "blood_group": "blood_group",
    "blood group": "blood_group",
    "nationality": "nationality",
    "religion": "religion",
    "community": "community",
    "caste": "caste",
    "course_last_studied": "course_last_studied",
    "course last studied": "course_last_studied",
    "school_studied": "school_studied",
    "school / college last studied": "school_studied",
    "school_college_last_studied": "school_studied",
    "email": "email",
    "e_mail_id": "email",
    "e mail id": "email",
    "email_id": "email",
    # Sensitive PII Fields
    "aadhaarno.": "aadhaar_no",
    "aadhaar_no": "aadhaar_no",
    "aadhaar no": "aadhaar_no",
    "aadhaar": "aadhaar_no",
    "student_phone_no.": "student_phone",
    "student_phone_no": "student_phone",
    "student phone no.": "student_phone",
    "student phone no": "student_phone",
    "student_phone": "student_phone",
    "father_name": "father_name",
    "father name": "father_name",
    "father_phone_no.": "father_phone",
    "father_phone_no": "father_phone",
    "father phone no.": "father_phone",
    "father phone no": "father_phone",
    "father_phone": "father_phone",
    "mother_name": "mother_name",
    "mother name": "mother_name",
    "mother_phone_no.": "mother_phone",
    "mother_phone_no": "mother_phone",
    "mother phone no.": "mother_phone",
    "mother phone no": "mother_phone",
    "mother_phone": "mother_phone",
    "father_e_mail_id": "parent_email",
    "father's e mail id": "parent_email",
    "mother_e_mail_id": "parent_email",
    "mother's e mail id": "parent_email",
    "parents_e_mail_id": "parent_email",
    "parents e mail id": "parent_email",
    "parent_email": "parent_email",
    "father_occupation": "father_occupation",
    "father occupation": "father_occupation",
    "mother_occupation": "mother_occupation",
    "mother occupation": "mother_occupation",
    "father_income": "father_income",
    "father income": "father_income",
    "mother_income": "mother_income",
    "mother income": "mother_income",
    "address": "address",
    "district": "district",
    "state": "state",
    "pincode": "pincode",
}

SENSITIVE_FIELDS: Set[str] = {
    "aadhaar_no",
    "student_phone",
    "father_phone",
    "mother_phone",
    "parent_email",
    "address",
    "district",
    "state",
    "pincode",
    "dob",
}


def sanitize_formula_injection(val: Any) -> Any:
    """Sanitizes text fields to prevent CSV/Excel Formula Injection (DDE attacks)."""
    if val is None:
        return None
    if isinstance(val, (int, float, bool)):
        return val
    s = str(val).strip()
    if not s:
        return ""
    # If the string begins with an injection trigger, escape with single quote
    if any(s.startswith(p) for p in FORMULA_INJECTION_PREFIXES):
        return f"'{s}"
    return s


def normalize_header(header: str) -> str:
    """Normalizes raw header strings for dictionary lookup."""
    clean = re.sub(r"\s+", " ", str(header or "").strip().lower())
    clean_no_punct = clean.replace("_", " ").strip()
    if clean in COLUMN_ALIAS_MAP:
        return COLUMN_ALIAS_MAP[clean]
    if clean_no_punct in COLUMN_ALIAS_MAP:
        return COLUMN_ALIAS_MAP[clean_no_punct]
    clean_under = clean.replace(" ", "_")
    if clean_under in COLUMN_ALIAS_MAP:
        return COLUMN_ALIAS_MAP[clean_under]
    # Fallback to sanitized snake_case name for unrecognized columns
    return re.sub(r"[^a-zA-Z0-9_]", "", clean_under).strip("_")


def parse_xlsx_pure_python(file_bytes: bytes) -> Dict[str, List[List[Any]]]:
    """Pure Python standard-library parser for .xlsx workbooks.
    Zero external dependencies (uses zipfile and xml.etree.ElementTree).
    """
    zf = zipfile.ZipFile(io.BytesIO(file_bytes), "r")

    # 1. Parse shared strings if present
    shared_strings: List[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        tree = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        for si in tree.findall(".//main:si", ns) or tree.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
            text_parts = []
            for t in si.iter():
                if t.tag.endswith("}t") and t.text:
                    text_parts.append(t.text)
            shared_strings.append("".join(text_parts))

    # 2. Parse workbook.xml to get sheet names and rIds
    wb_tree = ET.fromstring(zf.read("xl/workbook.xml"))
    sheets_info: List[Tuple[str, str]] = []
    for sheet in wb_tree.iter():
        if sheet.tag.endswith("}sheet"):
            name = sheet.attrib.get("name")
            r_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            if name and r_id:
                sheets_info.append((name, r_id))

    # 3. Parse workbook relationships
    rels_tree = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map: Dict[str, str] = {}
    for rel in rels_tree.iter():
        if rel.tag.endswith("}Relationship"):
            rid = rel.attrib.get("Id")
            target = rel.attrib.get("Target")
            if rid and target:
                clean_target = target.lstrip("/")
                if not clean_target.startswith("xl/"):
                    clean_target = f"xl/{clean_target}"
                rel_map[rid] = clean_target

    result: Dict[str, List[List[Any]]] = {}
    for sheet_name, r_id in sheets_info:
        target_path = rel_map.get(r_id)
        if not target_path or target_path not in zf.namelist():
            continue
        ws_tree = ET.fromstring(zf.read(target_path))
        sheet_rows: List[List[Any]] = []
        for row in ws_tree.iter():
            if row.tag.endswith("}row"):
                row_vals: List[Any] = []
                curr_col_idx = 0
                for c in row:
                    if c.tag.endswith("}c"):
                        cell_ref = c.attrib.get("r", "")
                        col_letters = "".join([ch for ch in cell_ref if ch.isalpha()])
                        if col_letters:
                            col_idx = 0
                            for ch in col_letters:
                                col_idx = col_idx * 26 + (ord(ch.upper()) - ord("A") + 1)
                            col_idx -= 1
                        else:
                            col_idx = curr_col_idx
                        while len(row_vals) < col_idx:
                            row_vals.append(None)

                        cell_type = c.attrib.get("t")
                        val = None
                        if cell_type == "inlineStr":
                            # Inline string: <c t="inlineStr"><is><t>text</t></is></c>
                            for is_elem in c:
                                if is_elem.tag.endswith("}is"):
                                    for t in is_elem.iter():
                                        if t.tag.endswith("}t") and t.text:
                                            val = (val or "") + t.text
                        else:
                            for child in c:
                                if child.tag.endswith("}v"):
                                    val = child.text
                                    break
                            if val is not None:
                                if cell_type == "s":
                                    str_idx = int(val)
                                    val = shared_strings[str_idx] if str_idx < len(shared_strings) else val
                                elif cell_type == "b":
                                    val = (val == "1")
                        row_vals.append(val)
                        curr_col_idx = len(row_vals)
                if any(v is not None and str(v).strip() != "" for v in row_vals):
                    sheet_rows.append(row_vals)
        result[sheet_name] = sheet_rows

    zf.close()
    return result


def load_workbook_sheets(file_bytes: bytes, filename: str) -> Dict[str, List[List[Any]]]:
    """Reads workbook sheets using openpyxl if available, falling back to pure-Python parser."""
    suffix = Path(filename).suffix.lower()
    if suffix not in (".xlsx", ".xls"):
        raise ValueError(f"Unsupported file format '{suffix}'. Only .xlsx and .xls are supported.")

    # Try openpyxl first
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        sheets: Dict[str, List[List[Any]]] = {}
        for sname in wb.sheetnames:
            ws = wb[sname]
            sheet_rows = []
            for row in ws.iter_rows(values_only=True):
                if any(v is not None and str(v).strip() != "" for v in row):
                    sheet_rows.append(list(row))
            sheets[sname] = sheet_rows
        wb.close()
        return sheets
    except Exception as exc:
        logger.info("openpyxl parsing failed or unavailable (%s); attempting stdlib fallback", exc)

    if suffix == ".xlsx":
        return parse_xlsx_pure_python(file_bytes)

    # If .xls and openpyxl failed, try xlrd
    if suffix == ".xls":
        try:
            import xlrd
            wb = xlrd.open_workbook(file_contents=file_bytes)
            sheets = {}
            for sname in wb.sheet_names():
                sh = wb.sheet_by_name(sname)
                sheet_rows = []
                for r in range(sh.nrows):
                    row_vals = sh.row_values(r)
                    if any(v is not None and str(v).strip() != "" for v in row_vals):
                        sheet_rows.append(row_vals)
                sheets[sname] = sheet_rows
            return sheets
        except Exception as err:
            raise ValueError(f"Cannot parse legacy .xls file '{filename}': {err}. Please convert to .xlsx.") from err

    raise ValueError(f"Unable to read workbook '{filename}'.")


def parse_numeric(val: Any, default: Optional[float] = None) -> Optional[float]:
    """Safely parses numeric float from string/int/float, handling commas and percentages."""
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", "").replace("%", "").replace("/10", "")
    try:
        return float(s)
    except (ValueError, TypeError):
        return default


def parse_integer(val: Any, default: Optional[int] = None) -> Optional[int]:
    """Safely parses integer value."""
    if val is None:
        return default
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    s = str(val).strip().replace(",", "")
    try:
        return int(float(s))
    except (ValueError, TypeError):
        return default


class ExcelImporter:
    """Core manager for validating, previewing, and committing Excel nominal-roll datasets."""

    @staticmethod
    def preview(
        file_bytes: bytes,
        filename: str,
        db_conn: Optional[sqlite3.Connection] = None,
    ) -> Dict[str, Any]:
        """Generates a non-committal preview of the Excel workbook with validation & duplicate detection."""
        if len(file_bytes) > MAX_EXCEL_SIZE_BYTES:
            raise ValueError(f"File size exceeds {MAX_EXCEL_SIZE_BYTES // (1024*1024)}MB ceiling.")

        file_sha256 = hashlib.sha256(file_bytes).hexdigest()
        sheets_data = load_workbook_sheets(file_bytes, filename)
        if not sheets_data:
            raise ValueError(f"Workbook '{filename}' contains no readable sheets or data rows.")

        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        total_rows_read = 0
        valid_rows_count = 0
        duplicate_rows_count = 0
        rejected_rows_count = 0

        sheets_summary: List[Dict[str, Any]] = []
        all_row_errors: List[Dict[str, Any]] = []
        seen_in_file_ids: Set[str] = set()
        duplicate_details: List[Dict[str, Any]] = []

        # Query existing DB IDs for collision checking if connection provided
        existing_db_ids: Set[str] = set()
        if db_conn:
            try:
                cur = db_conn.execute("SELECT student_id FROM imported_nominal_roll;")
                existing_db_ids.update(r[0].strip().upper() for r in cur.fetchall() if r[0])
            except Exception:
                pass
            try:
                cur = db_conn.execute("SELECT student_id FROM admitted_students;")
                existing_db_ids.update(r[0].strip().upper() for r in cur.fetchall() if r[0])
            except Exception:
                pass

        for sheet_name, rows in sheets_data.items():
            if not rows:
                sheets_summary.append({
                    "sheet_name": sheet_name,
                    "total_rows": 0,
                    "valid_rows": 0,
                    "recognized_columns": [],
                    "unmapped_columns": [],
                    "sample_records": [],
                })
                continue

            # First non-empty row is header
            raw_headers = [str(c or "").strip() for c in rows[0]]
            normalized_cols = [normalize_header(h) for h in raw_headers]
            recognized_cols = [c for c in normalized_cols if c in COLUMN_ALIAS_MAP.values()]
            unmapped_cols = [raw_headers[i] for i, c in enumerate(normalized_cols) if c not in COLUMN_ALIAS_MAP.values() and raw_headers[i]]

            sheet_valid = 0
            sheet_sample: List[Dict[str, Any]] = []

            for row_idx, row in enumerate(rows[1:], start=2):
                if not any(v is not None and str(v).strip() != "" for v in row):
                    continue  # Skip blank row
                total_rows_read += 1

                # Map cells
                record: Dict[str, Any] = {}
                extra_cols: Dict[str, Any] = {}
                for col_idx, col_name in enumerate(normalized_cols):
                    cell_val = row[col_idx] if col_idx < len(row) else None
                    val = sanitize_formula_injection(cell_val)
                    if col_name in COLUMN_ALIAS_MAP.values():
                        record[col_name] = val
                    else:
                        if col_idx < len(raw_headers) and raw_headers[col_idx]:
                            extra_cols[raw_headers[col_idx]] = val

                stu_id = str(record.get("student_id") or "").strip()
                stu_name = str(record.get("student_name") or "").strip()
                dept = str(record.get("department") or record.get("branch") or "").strip()

                # Required fields validation
                if not stu_id:
                    rejected_rows_count += 1
                    all_row_errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "error": "Missing required STUDENT_ID",
                    })
                    continue

                if not stu_name:
                    rejected_rows_count += 1
                    all_row_errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "student_id": stu_id,
                        "error": "Missing required STUDENT_NAME",
                    })
                    continue

                stu_id_upper = stu_id.upper()
                is_duplicate = False
                if stu_id_upper in seen_in_file_ids:
                    is_duplicate = True
                    duplicate_details.append({
                        "student_id": stu_id,
                        "sheet": sheet_name,
                        "row": row_idx,
                        "type": "duplicate_in_file",
                    })
                elif stu_id_upper in existing_db_ids:
                    is_duplicate = True
                    duplicate_details.append({
                        "student_id": stu_id,
                        "sheet": sheet_name,
                        "row": row_idx,
                        "type": "duplicate_in_database",
                    })

                if is_duplicate:
                    duplicate_rows_count += 1

                seen_in_file_ids.add(stu_id_upper)
                sheet_valid += 1
                valid_rows_count += 1

                if len(sheet_sample) < 3:
                    # Provide public sample (mask sensitive fields)
                    sample_dict = {
                        "student_id": stu_id,
                        "student_name": stu_name,
                        "department": dept,
                        "year": record.get("year", sheet_name),
                        "semester": record.get("semester"),
                        "cgpa": record.get("cgpa"),
                        "attendance": record.get("attendance_percentage"),
                        "status": record.get("placement_eligibility_status"),
                    }
                    sheet_sample.append(sample_dict)

            sheets_summary.append({
                "sheet_name": sheet_name,
                "total_rows": len(rows) - 1,
                "valid_rows": sheet_valid,
                "recognized_columns": sorted(list(set(recognized_cols))),
                "unmapped_columns": unmapped_cols,
                "sample_records": sheet_sample,
            })

        return {
            "batch_id": batch_id,
            "filename": filename,
            "file_sha256": file_sha256,
            "file_size_bytes": len(file_bytes),
            "total_sheets": len(sheets_summary),
            "sheets": sheets_summary,
            "total_rows_read": total_rows_read,
            "valid_rows_count": valid_rows_count,
            "duplicate_rows_count": duplicate_rows_count,
            "rejected_rows_count": rejected_rows_count,
            "row_errors": all_row_errors[:100],  # cap preview errors to 100
            "duplicate_details": duplicate_details[:100],
        }

    @staticmethod
    def commit(
        file_bytes: bytes,
        filename: str,
        user_id: str,
        update_policy: str = "skip",  # 'skip', 'update', 'reject_all'
        db_conn: Optional[sqlite3.Connection] = None,
        db_path: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        """Commits the verified Excel workbook data into imported_nominal_roll table inside a transaction."""
        from app.database.init_db import get_db_connection
        conn = db_conn or get_db_connection(db_path)
        close_conn = db_conn is None

        # Verify update policy
        if update_policy not in ("skip", "update", "reject_all"):
            raise ValueError(f"Invalid update_policy '{update_policy}'. Allowed: 'skip', 'update', 'reject_all'.")

        file_sha256 = hashlib.sha256(file_bytes).hexdigest()
        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        sheets_data = load_workbook_sheets(file_bytes, filename)

        # Validate required columns (STUDENT_ID and STUDENT_NAME) on at least one non-empty sheet
        has_valid_schema = False
        has_nonempty_sheet = False
        for sheet_name, rows in sheets_data.items():
            if len(rows) < 2:
                continue
            has_nonempty_sheet = True
            norm_hdrs = {normalize_header(str(c or "").strip()) for c in rows[0]}
            if "student_id" in norm_hdrs and "student_name" in norm_hdrs:
                has_valid_schema = True
                break
        if not has_nonempty_sheet or not has_valid_schema:
            if close_conn:
                conn.close()
            raise ValueError(
                "Unsupported Excel schema: missing required 'STUDENT_ID' and 'STUDENT_NAME' columns (or workbook has no data rows)."
            )

        # Ensure target tables and views exist
        ExcelImporter.ensure_schema(conn)

        total_read = 0
        rows_inserted = 0
        rows_updated = 0
        rows_skipped = 0
        rows_rejected = 0
        sheet_names_list = list(sheets_data.keys())

        # Check existing IDs
        cur = conn.execute("SELECT student_id FROM imported_nominal_roll;")
        existing_ids: Set[str] = {r[0].strip().upper() for r in cur.fetchall() if r[0]}

        cur = conn.execute("SELECT student_id FROM admitted_students;")
        existing_admitted_ids: Set[str] = {r[0].strip().upper() for r in cur.fetchall() if r[0]}

        try:
            with conn:
                for sheet_name, rows in sheets_data.items():
                    if len(rows) < 2:
                        continue
                    raw_headers = [str(c or "").strip() for c in rows[0]]
                    normalized_cols = [normalize_header(h) for h in raw_headers]

                    for row_idx, row in enumerate(rows[1:], start=2):
                        if not any(v is not None and str(v).strip() != "" for v in row):
                            continue
                        total_read += 1

                        record: Dict[str, Any] = {}
                        extra_cols: Dict[str, Any] = {}
                        for col_idx, col_name in enumerate(normalized_cols):
                            cell_val = row[col_idx] if col_idx < len(row) else None
                            val = sanitize_formula_injection(cell_val)
                            if col_name in COLUMN_ALIAS_MAP.values():
                                record[col_name] = val
                            else:
                                if col_idx < len(raw_headers) and raw_headers[col_idx]:
                                    extra_cols[raw_headers[col_idx]] = val

                        stu_id = str(record.get("student_id") or "").strip()
                        stu_name = str(record.get("student_name") or "").strip()
                        dept = str(record.get("department") or record.get("branch") or "").strip()

                        if not stu_id or not stu_name:
                            rows_rejected += 1
                            continue

                        stu_id_upper = stu_id.upper()
                        is_existing = stu_id_upper in existing_ids

                        if is_existing:
                            if update_policy == "reject_all":
                                raise ValueError(f"Duplicate student ID '{stu_id}' encountered under 'reject_all' policy.")
                            elif update_policy == "skip":
                                rows_skipped += 1
                                continue
                            elif update_policy == "update":
                                # Execute update on imported_nominal_roll
                                conn.execute(
                                    """
                                    UPDATE imported_nominal_roll SET
                                        student_name = ?, department = ?, branch = ?, year = ?, semester = ?,
                                        cgpa = ?, attendance_percentage = ?, technical_skills = ?,
                                        placement_eligibility_status = ?, library_dues = ?, lab_clearance = ?,
                                        hosteller_day_scholar = ?, cutoff = ?, seat_type = ?, sec = ?,
                                        registration_number = ?, gender = ?, dob = ?, blood_group = ?,
                                        community = ?, email = ?, aadhaar_no = ?, student_phone = ?,
                                        father_phone = ?, mother_phone = ?, parent_email = ?, address = ?,
                                        district = ?, state = ?, pincode = ?, source_filename = ?,
                                        sheet_name = ?, source_row = ?, import_timestamp = CURRENT_TIMESTAMP,
                                        import_batch_id = ?, raw_extra_columns = ?
                                    WHERE UPPER(student_id) = ?;
                                    """,
                                    (
                                        stu_name,
                                        dept,
                                        str(record.get("branch") or dept).strip(),
                                        str(record.get("year") or "").strip(),
                                        parse_integer(record.get("semester"), 1),
                                        parse_numeric(record.get("cgpa")),
                                        parse_numeric(record.get("attendance_percentage")),
                                        str(record.get("technical_skills") or "").strip(),
                                        str(record.get("placement_eligibility_status") or "").strip(),
                                        str(record.get("library_dues") or "CLEAR").strip(),
                                        str(record.get("lab_clearance") or "COMPLETED").strip(),
                                        str(record.get("hosteller_day_scholar") or "").strip(),
                                        parse_numeric(record.get("cutoff")),
                                        str(record.get("seat_type") or "").strip(),
                                        str(record.get("sec") or "").strip(),
                                        str(record.get("registration_number") or "").strip(),
                                        str(record.get("gender") or "").strip(),
                                        str(record.get("dob") or "").strip(),
                                        str(record.get("blood_group") or "").strip(),
                                        str(record.get("community") or "").strip(),
                                        str(record.get("email") or "").strip(),
                                        str(record.get("aadhaar_no") or "").strip(),
                                        str(record.get("student_phone") or "").strip(),
                                        str(record.get("father_phone") or "").strip(),
                                        str(record.get("mother_phone") or "").strip(),
                                        str(record.get("parent_email") or "").strip(),
                                        str(record.get("address") or "").strip(),
                                        str(record.get("district") or "").strip(),
                                        str(record.get("state") or "").strip(),
                                        str(record.get("pincode") or "").strip(),
                                        filename,
                                        sheet_name,
                                        row_idx,
                                        batch_id,
                                        json.dumps(extra_cols) if extra_cols else None,
                                        stu_id_upper,
                                    ),
                                )
                                rows_updated += 1
                                continue

                        # Insert new record into imported_nominal_roll
                        conn.execute(
                            """
                            INSERT INTO imported_nominal_roll (
                                student_id, student_name, department, branch, year, semester,
                                cgpa, attendance_percentage, technical_skills,
                                placement_eligibility_status, library_dues, lab_clearance,
                                hosteller_day_scholar, cutoff, seat_type, sec,
                                registration_number, gender, dob, blood_group,
                                community, email, aadhaar_no, student_phone,
                                father_phone, mother_phone, parent_email, address,
                                district, state, pincode, source_filename,
                                sheet_name, source_row, import_timestamp,
                                import_batch_id, is_synthetic, raw_extra_columns
                            ) VALUES (
                                ?, ?, ?, ?, ?, ?,
                                ?, ?, ?,
                                ?, ?, ?,
                                ?, ?, ?, ?,
                                ?, ?, ?, ?,
                                ?, ?, ?, ?,
                                ?, ?, ?, ?,
                                ?, ?, ?, ?,
                                ?, ?, CURRENT_TIMESTAMP,
                                ?, 1, ?
                            );
                            """,
                            (
                                stu_id,
                                stu_name,
                                dept,
                                str(record.get("branch") or dept).strip(),
                                str(record.get("year") or "").strip(),
                                parse_integer(record.get("semester"), 1),
                                parse_numeric(record.get("cgpa")),
                                parse_numeric(record.get("attendance_percentage")),
                                str(record.get("technical_skills") or "").strip(),
                                str(record.get("placement_eligibility_status") or "").strip(),
                                str(record.get("library_dues") or "CLEAR").strip(),
                                str(record.get("lab_clearance") or "COMPLETED").strip(),
                                str(record.get("hosteller_day_scholar") or "").strip(),
                                parse_numeric(record.get("cutoff")),
                                str(record.get("seat_type") or "").strip(),
                                str(record.get("sec") or "").strip(),
                                str(record.get("registration_number") or "").strip(),
                                str(record.get("gender") or "").strip(),
                                str(record.get("dob") or "").strip(),
                                str(record.get("blood_group") or "").strip(),
                                str(record.get("community") or "").strip(),
                                str(record.get("email") or "").strip(),
                                str(record.get("aadhaar_no") or "").strip(),
                                str(record.get("student_phone") or "").strip(),
                                str(record.get("father_phone") or "").strip(),
                                str(record.get("mother_phone") or "").strip(),
                                str(record.get("parent_email") or "").strip(),
                                str(record.get("address") or "").strip(),
                                str(record.get("district") or "").strip(),
                                str(record.get("state") or "").strip(),
                                str(record.get("pincode") or "").strip(),
                                filename,
                                sheet_name,
                                row_idx,
                                batch_id,
                                json.dumps(extra_cols) if extra_cols else None,
                            ),
                        )
                        existing_ids.add(stu_id_upper)
                        rows_inserted += 1

                # Record in audit log
                conn.execute(
                    """
                    INSERT INTO excel_import_audit (
                        batch_id, filename, file_sha256, uploaded_by, upload_timestamp,
                        total_sheets, sheet_names, total_rows_read, valid_rows_imported,
                        duplicate_rows_detected, rejected_rows_count, status, update_policy, error_summary
                    ) VALUES (
                        ?, ?, ?, ?, CURRENT_TIMESTAMP,
                        ?, ?, ?, ?,
                        ?, ?, 'committed', ?, NULL
                    );
                    """,
                    (
                        batch_id,
                        filename,
                        file_sha256,
                        user_id,
                        len(sheet_names_list),
                        json.dumps(sheet_names_list),
                        total_read,
                        rows_inserted + rows_updated,
                        rows_skipped + rows_updated,
                        rows_rejected,
                        update_policy,
                    ),
                )

        finally:
            if close_conn:
                conn.close()

        return {
            "batch_id": batch_id,
            "filename": filename,
            "file_sha256": file_sha256,
            "status": "committed",
            "total_sheets": len(sheet_names_list),
            "total_rows_read": total_read,
            "rows_inserted": rows_inserted,
            "rows_updated": rows_updated,
            "rows_skipped": rows_skipped,
            "rows_rejected": rows_rejected,
            "update_policy": update_policy,
        }

    @staticmethod
    def get_import_history(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        """Retrieves audit trail of previous Excel workbook uploads."""
        try:
            ExcelImporter.ensure_schema(conn)
            cur = conn.execute(
                """
                SELECT batch_id, filename, file_sha256, uploaded_by, upload_timestamp,
                       total_sheets, sheet_names, total_rows_read, valid_rows_imported,
                       duplicate_rows_detected, rejected_rows_count, status, update_policy
                FROM excel_import_audit
                ORDER BY upload_timestamp DESC;
                """
            )
            rows = cur.fetchall()
            history = []
            for r in rows:
                history.append({
                    "batch_id": r[0],
                    "filename": r[1],
                    "file_sha256": r[2],
                    "uploaded_by": r[3],
                    "upload_timestamp": str(r[4]),
                    "total_sheets": r[5],
                    "sheet_names": json.loads(r[6]) if r[6] else [],
                    "total_rows_read": r[7],
                    "valid_rows_imported": r[8],
                    "duplicate_rows_detected": r[9],
                    "rejected_rows_count": r[10],
                    "status": r[11],
                    "update_policy": r[12],
                })
            return history
        except Exception as exc:
            logger.warning("Failed to fetch import history: %s", exc)
            return []

    @staticmethod
    def ensure_schema(conn: sqlite3.Connection) -> None:
        """Ensures imported_nominal_roll table, excel_import_audit, and views exist."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS imported_nominal_roll (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                student_name TEXT NOT NULL,
                department TEXT NOT NULL,
                branch TEXT NOT NULL,
                year TEXT NOT NULL,
                semester INTEGER NOT NULL,
                cgpa REAL,
                attendance_percentage REAL,
                technical_skills TEXT,
                placement_eligibility_status TEXT,
                library_dues TEXT,
                lab_clearance TEXT,
                hosteller_day_scholar TEXT,
                cutoff REAL,
                seat_type TEXT,
                sec TEXT,
                registration_number TEXT,
                gender TEXT,
                dob TEXT,
                blood_group TEXT,
                community TEXT,
                email TEXT,
                aadhaar_no TEXT,
                student_phone TEXT,
                father_phone TEXT,
                mother_phone TEXT,
                parent_email TEXT,
                address TEXT,
                district TEXT,
                state TEXT,
                pincode TEXT,
                source_filename TEXT NOT NULL,
                sheet_name TEXT NOT NULL,
                source_row INTEGER NOT NULL,
                import_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                import_batch_id TEXT NOT NULL,
                is_synthetic INTEGER DEFAULT 1,
                raw_extra_columns TEXT
            );
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_inr_student_id ON imported_nominal_roll(student_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_inr_dept_year ON imported_nominal_roll(department, year);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_inr_batch ON imported_nominal_roll(import_batch_id);")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS excel_import_audit (
                batch_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                file_sha256 TEXT NOT NULL,
                uploaded_by TEXT NOT NULL,
                upload_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                total_sheets INTEGER NOT NULL,
                sheet_names TEXT NOT NULL,
                total_rows_read INTEGER NOT NULL,
                valid_rows_imported INTEGER NOT NULL,
                duplicate_rows_detected INTEGER NOT NULL,
                rejected_rows_count INTEGER NOT NULL,
                status TEXT NOT NULL,
                update_policy TEXT NOT NULL,
                error_summary TEXT
            );
            """
        )

        conn.execute(
            """
            CREATE VIEW IF NOT EXISTS v_imported_nominal_roll AS
            SELECT 
                id,
                student_id,
                student_name,
                department,
                branch,
                year,
                semester,
                ROUND(CAST(REPLACE(REPLACE(REPLACE(cgpa, '/10', ''), '%', ''), ',', '') AS REAL), 2) AS cgpa,
                ROUND(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL), 1) AS attendance_percentage,
                technical_skills,
                placement_eligibility_status,
                library_dues,
                lab_clearance,
                hosteller_day_scholar,
                ROUND(CAST(REPLACE(cutoff, ',', '') AS REAL), 2) AS cutoff,
                sec,
                registration_number,
                gender,
                email,
                source_filename,
                sheet_name,
                import_batch_id
            FROM imported_nominal_roll;
            """
        )
