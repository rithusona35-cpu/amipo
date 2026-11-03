"""Synthetic Nominal Roll Generator for First Year UG Admitted Students (2026 - 2027).

Generates realistic, completely anonymized synthetic nominal roll data:
- Replaces all sensitive real PII (Aadhaar, phones, addresses, private emails, actual names)
  with synthetic realistic Indian academic records.
- Preserves exact sheet names, column headers, and statistical distributions of branches,
  quotas, cutoffs, hosteller/day scholar status, and admission dates.
- Enhances data with QA project requirements: STUDENT_ID, CGPA, ATTENDANCE_PERCENTAGE,
  TECHNICAL_SKILLS, PLACEMENT_ELIGIBILITY_STATUS, and SEMESTER.
- Outputs multi-sheet Excel file and consolidated CSV.
"""

from datetime import date, timedelta
import math
from pathlib import Path
import random
from typing import Any, Dict, List, Tuple
import openpyxl
import pandas as pd

# Random seed for reproducibility
random.seed(42)

# Source and target paths
import os
DOWNLOADS_DIR = Path(os.environ.get("DOWNLOADS_DIR", Path.home() / "Downloads"))
RAW_EXCEL_PATH = Path(os.environ.get("RAW_NOMINAL_ROLL_PATH", DOWNLOADS_DIR / "First year UG Admitted Students Nominal Roll 2026 - 2027.xlsx"))
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_EXCEL_LOCAL = PROJECT_ROOT / "data" / "database" / "First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx"
OUTPUT_EXCEL_DOWNLOADS = DOWNLOADS_DIR / "First year UG Admitted Students Nominal Roll 2026 - 2027_SYNTHETIC.xlsx"
OUTPUT_CSV = PROJECT_ROOT / "data" / "database" / "admitted_students_nominal_roll_2026_2027.csv"

# Diverse synthetic Indian names
FIRST_NAMES_MALE = [
    "Aarav", "Aditya", "Akash", "Amit", "Anand", "Anirudh", "Arjun", "Ashwin",
    "Bala", "Bharath", "Chetan", "Deepak", "Dinesh", "Ganesh", "Gautam", "Gokul",
    "Hari", "Harish", "Hemant", "Karthik", "Kiran", "Kishore", "Krishna", "Madhav",
    "Manoj", "Mithun", "Mukesh", "Naveen", "Nikhil", "Nitin", "Pranav", "Prashanth",
    "Praveen", "Rahul", "Rajesh", "Rakesh", "Ramesh", "Rohan", "Rohit", "Sachin",
    "Sai", "Sanjay", "Santhosh", "Saravanan", "Sathish", "Siddharth", "Siva",
    "Sridhar", "Suresh", "Surya", "Tarun", "Varun", "Vignesh", "Vijay", "Vikram",
    "Vinoth", "Vishal", "Vivek", "Yash", "Yuvaraj"
]

FIRST_NAMES_FEMALE = [
    "Aadhya", "Aishwarya", "Akshaya", "Amrita", "Ananya", "Anitha", "Anupama",
    "Archana", "Bhavana", "Chithra", "Deepa", "Divya", "Gayathri", "Geetha",
    "Harini", "Ishita", "Janani", "Kavya", "Keerthi", "Lavanya", "Madhumitha",
    "Malathi", "Meera", "Monika", "Nandhini", "Nisha", "Nithya", "Pavithra",
    "Pooja", "Pranavi", "Preethi", "Priya", "Radhika", "Rakshitha", "Ramya",
    "Raveena", "Rithika", "Rohini", "Sahana", "Sandhya", "Sangeetha", "Saranya",
    "Shalini", "Shreya", "Sneha", "Soundarya", "Sowmya", "Srinidhi", "Subhashini",
    "Swathi", "Tanvi", "Uma", "Vaishnavi", "Vandana", "Varsha", "Vidya", "Yamini"
]

LAST_NAMES = [
    "Sharma", "Verma", "Patel", "Iyer", "Sundaram", "Reddy", "Nair", "Rao",
    "Kumar", "Gupta", "Joshi", "Menon", "Bansal", "Murthy", "Roy", "Deshmukh",
    "Malhotra", "Sen", "Bhat", "Ghosh", "Raman", "Nambiar", "Pillai", "Mudaliar",
    "Gounder", "Naidu", "Chettiar", "Nadar", "Kulkarni", "Kaur", "Singh", "Prasad",
    "Subramanian", "Venkatesh", "Krishnan", "Rajagopalan", "Balaji", "Chandran",
    "Narayanan", "Raghavan", "Swaminathan", "Viswanathan", "Gopalakrishnan", "Pandian"
]

FATHER_OCCUPATIONS = [
    "Software Engineer", "Civil Engineer", "Government Officer", "School Principal",
    "Chartered Accountant", "Business Owner", "Bank Manager", "College Professor",
    "Medical Practitioner", "Pharmacist", "Defense Personnel", "Advocate",
    "Electrical Contractor", "Automobile Dealer", "Senior Auditor", "Agriculturalist"
]

MOTHER_OCCUPATIONS = [
    "Homemaker", "Teacher", "Nurse", "Bank Officer", "Professor", "HR Manager",
    "Accountant", "Data Analyst", "Medical Consultant", "Civil Servant", "Architect"
]

DISTRICTS_TN = [
    ("Coimbatore", "641001", "TAMILNADU"),
    ("Chennai", "600001", "TAMILNADU"),
    ("Madurai", "625001", "TAMILNADU"),
    ("Salem", "636001", "TAMILNADU"),
    ("Tiruchirappalli", "620001", "TAMILNADU"),
    ("Tirunelveli", "627001", "TAMILNADU"),
    ("Erode", "638001", "TAMILNADU"),
    ("Vellore", "632001", "TAMILNADU"),
    ("Thanjavur", "613001", "TAMILNADU"),
    ("Kanchipuram", "631501", "TAMILNADU"),
    ("Tiruppur", "641601", "TAMILNADU"),
    ("Dindigul", "624001", "TAMILNADU"),
    ("Theni", "625531", "TAMILNADU"),
    ("Namakkal", "637001", "TAMILNADU"),
    ("Karur", "639001", "TAMILNADU"),
    ("Bengaluru", "560001", "KARNATAKA"),
    ("Palakkad", "678001", "KERALA"),
    ("Ernakulam", "682001", "KERALA"),
]

SCHOOLS = [
    "Vidya Mandir Senior Secondary School",
    "DAV Boys Senior Secondary School",
    "Kendriya Vidyalaya No. 1",
    "St. John's Matriculation Higher Secondary School",
    "Bhavan's Rajaji Vidyashram",
    "Chinmaya Vidyalaya Higher Secondary School",
    "PSBB Millennium School",
    "SBOA Matriculation Higher Secondary School",
    "Delhi Public School",
    "National Model Senior Secondary School",
    "Alvernia Matriculation Higher Secondary School",
    "G.R.G. Matriculation Higher Secondary School"
]

COMMUNITIES = ["BC", "MBC", "OC", "SC", "ST"]
COMMUNITY_WEIGHTS = [0.45, 0.25, 0.15, 0.12, 0.03]

BLOOD_GROUPS = ["O+VE", "A+VE", "B+VE", "AB+VE", "O-VE", "A-VE", "B-VE"]
BLOOD_WEIGHTS = [0.38, 0.26, 0.24, 0.07, 0.03, 0.01, 0.01]

BRANCH_CUTOFF_MEANS = {
    "CSE": 188.5,
    "AI&DS": 186.0,
    "IT": 183.5,
    "MTECH CSE": 185.0,
    "ECE": 178.0,
    "EEE": 172.0,
    "EIE": 168.0,
    "BME": 165.0,
    "R&A": 170.0,
    "AERO": 164.0,
    "MECH": 158.0,
    "CIVIL": 152.0,
}

DEPARTMENT_MAP = {
    "CSE": "Computer Science and Engineering",
    "IT": "Information Technology",
    "AI&DS": "Artificial Intelligence and Data Science",
    "MTECH CSE": "Computer Science (Integrated M.Tech)",
    "ECE": "Electronics and Communication Engineering",
    "EEE": "Electrical and Electronics Engineering",
    "EIE": "Electronics and Instrumentation Engineering",
    "BME": "Biomedical Engineering",
    "MECH": "Mechanical Engineering",
    "CIVIL": "Civil Engineering",
    "AERO": "Aeronautical Engineering",
    "R&A": "Robotics and Automation",
}

DEPARTMENT_SKILLS = {
    "CSE": ["Python", "C++", "Java", "Data Structures", "SQL", "Linux", "Git"],
    "IT": ["Web Technologies", "Python", "JavaScript", "Cloud Computing", "Database Systems"],
    "AI&DS": ["Python", "Machine Learning", "Data Analytics", "Pandas", "PyTorch", "SQL"],
    "MTECH CSE": ["Advanced Algorithms", "Python", "Deep Learning", "Distributed Systems", "Docker"],
    "ECE": ["Circuit Design", "Verilog", "Embedded C", "MATLAB", "Microcontrollers"],
    "EEE": ["Power Systems", "PLC/SCADA", "MATLAB/Simulink", "Electric Drives", "Circuit Analysis"],
    "EIE": ["Sensors & Transducers", "Industrial Automation", "LabVIEW", "Control Systems"],
    "BME": ["Biomedical Instrumentation", "Medical Imaging", "Biosignal Processing", "MATLAB"],
    "MECH": ["AutoCAD", "SolidWorks", "ANSYS", "Thermodynamics", "CNC Machining"],
    "CIVIL": ["AutoCAD Civil 3D", "STAAD.Pro", "Revit", "Structural Analysis", "Surveying"],
    "AERO": ["Aerodynamics", "CATIA", "Computational Fluid Dynamics", "Flight Mechanics"],
    "R&A": ["Robot Operating System (ROS)", "Embedded C", "Computer Vision", "PLC Programming"],
}

SHEET_ROW_COUNTS = {
    "MECH": 86,
    "EEE": 86,
    "ECE": 186,
    "CSE": 183,
    "IT": 121,
    "EIE": 61,
    "BME": 59,
    "AERO": 52,
    "CIVIL": 56,
    "R&A": 58,
    "AI&DS": 90,
    "MTECH CSE": 58,
}


def generate_random_dob() -> str:
    """Generates DOB for 2026 first-year students (typically 17-18 years old in 2026)."""
    start_date = date(2007, 1, 1)
    end_date = date(2008, 12, 31)
    delta = end_date - start_date
    rand_days = random.randint(0, delta.days)
    d = start_date + timedelta(days=rand_days)
    return d.strftime("%d.%m.%Y")


def generate_admission_date() -> str:
    """Generates admission date between June 15, 2026 and August 20, 2026."""
    start_date = date(2026, 6, 15)
    end_date = date(2026, 8, 20)
    delta = end_date - start_date
    rand_days = random.randint(0, delta.days)
    d = start_date + timedelta(days=rand_days)
    return d.strftime("%d.%m.%Y")


def generate_phone(prefix: str = "98") -> str:
    return f"{prefix}{random.randint(10000000, 99999999)}"


def generate_aadhaar() -> str:
    # 12 digits, completely synthetic
    return f"{random.randint(2000, 9999)}{random.randint(1000, 9999)}{random.randint(1000, 9999)}"


def generate_synthetic_record(branch: str, seq_num: int, global_id: int) -> Dict[str, Any]:
    gender = "MALE" if random.random() < 0.62 else "FEMALE"
    first_name = random.choice(FIRST_NAMES_MALE if gender == "MALE" else FIRST_NAMES_FEMALE)
    last_name = random.choice(LAST_NAMES)
    student_name = f"{first_name.upper()} {last_name.upper()}"

    father_first = random.choice(FIRST_NAMES_MALE)
    father_name = f"{father_first.upper()} {last_name.upper()}"
    mother_first = random.choice(FIRST_NAMES_FEMALE)
    mother_name = f"{mother_first.upper()} {last_name.upper()}"

    dist_info = random.choice(DISTRICTS_TN)
    district, pincode, state = dist_info

    seat_type = random.choices(["GOVERNMENT", "MANAGEMENT", "LAP/PMSS"], weights=[0.68, 0.28, 0.04])[0]
    hosteller = "HOSTELLER" if random.random() < 0.45 else "DAY SCHOLAR"

    # Branch section assignment
    sec = "A" if seq_num <= 65 else ("B" if seq_num <= 130 else "C")

    # Registration number format: 71812601001 ..
    branch_codes = {
        "CSE": "01", "IT": "02", "ECE": "03", "EEE": "04", "MECH": "05",
        "CIVIL": "06", "AI&DS": "07", "R&A": "08", "AERO": "09", "BME": "10",
        "EIE": "11", "MTECH CSE": "12"
    }
    bcode = branch_codes.get(branch, "00")
    reg_no = f"718126{bcode}{seq_num:03d}"
    app_no = 500000 + global_id
    adm_no = 29000 + global_id

    # Cutoff generation (bounded 110.0 to 199.5)
    mean_cutoff = BRANCH_CUTOFF_MEANS.get(branch, 170.0)
    cutoff = round(min(199.5, max(115.0, random.gauss(mean_cutoff, 8.5))), 2)

    # Simulated CGPA correlated with cutoff (6.20 - 9.85)
    base_cgpa = 5.0 + (cutoff / 200.0) * 4.2
    cgpa = round(min(9.90, max(6.10, random.gauss(base_cgpa, 0.35))), 2)

    # Simulated Attendance (66.0% - 98.5%)
    attendance = round(min(98.5, max(66.0, random.gauss(82.5, 6.0))), 1)

    community = random.choices(COMMUNITIES, weights=COMMUNITY_WEIGHTS)[0]
    blood_group = random.choices(BLOOD_GROUPS, weights=BLOOD_WEIGHTS)[0]
    school = random.choice(SCHOOLS)
    board = random.choices(["STATE BOARD", "CBSE", "ICSE"], weights=[0.72, 0.24, 0.04])[0]

    email_clean = f"{first_name.lower()}.{last_name.lower()}{global_id % 100:02d}@institution.edu"
    father_email = f"{father_first.lower()}.{last_name.lower()}@gmail.com"
    mother_email = f"{mother_first.lower()}.{last_name.lower()}@gmail.com"

    father_inc = random.choice([250000, 350000, 480000, 600000, 750000, 950000, 1200000])
    mother_inc = random.choice([0, 0, 200000, 350000, 450000, 600000])

    address = f"NO. {random.randint(1, 150)}, {random.choice(['GANDHI STREET', 'TEMPLE ROAD', 'BHARATHIAR NAGAR', 'ANNA SALAI', 'RAJAGOPAL AVENUE'])}, {district.upper()}, {pincode}"

    file_dues_list = [
        "CLEAR", "CLEAR", "CLEAR",
        "12TH ORIGINAL MARKSHEET AWAITED",
        "COMMUNITY CERTIFICATE TO BE SUBMITTED",
        "INCOME CERTIFICATE PENDING",
        "TRANSFER CERTIFICATE ORIGINAL DUE"
    ]
    file_dues = random.choice(file_dues_list)

    # Select 3-4 skills
    skills_pool = DEPARTMENT_SKILLS.get(branch, ["Problem Solving", "C++", "Python", "Technical Documentation"])
    student_skills = random.sample(skills_pool, min(len(skills_pool), random.randint(3, 4)))
    skills_str = "; ".join(student_skills)

    placement_status = "Eligible for Corporate Drives" if cgpa >= 7.5 and attendance >= 75.0 else (
        "Conditional Eligibility (Academic Clearance Required)" if cgpa >= 6.5 else "Ineligible (CGPA Below Threshold)"
    )

    std_id = f"STU_2026_{global_id:04d}"

    record = {
        "SL NO": seq_num,
        "ADMISSION NUMBER": adm_no,
        "EMIS NUMBER": f"{random.randint(10000000000, 99999999999)}",
        "UMIS NUMBER": f"UMIS{global_id:05d}",
        "APPLICATION NO": app_no,
        "DATE OF ADMN": generate_admission_date(),
        "BRANCH": branch,
        "YEAR": "FIRST",
        "SEAT TYPE": seat_type,
        "SEC": sec,
        "REGISTRATION NUMBER": reg_no,
        "STUDENT NAME": student_name,
        "GENDER": gender,
        "DOB": generate_random_dob(),
        "AADHAARNO.": generate_aadhaar(),
        "FATHER NAME": father_name,
        "FATHER PHONE NO.": generate_phone("98"),
        "MOTHER NAME": mother_name,
        "MOTHER PHONE NO.": generate_phone("94"),
        "STUDENT PHONE NO.": generate_phone("90"),
        "FATHER OCCUPATION": random.choice(FATHER_OCCUPATIONS),
        "MOTHER OCCUPATION": random.choice(MOTHER_OCCUPATIONS),
        "FATHER INCOME": f"{father_inc:,}",
        "MOTHER INCOME": f"{mother_inc:,}",
        "ADDRESS": address,
        "DISTRICT": district.upper(),
        "STATE": state,
        "PINCODE": pincode,
        "BLOOD GROUP": blood_group,
        "NATIONALITY": "INDIAN",
        "RELIGION": "HINDU",
        "COMMUNITY": community,
        "CASTE": "GENERAL",
        "COURSE LAST STUDIED": "12TH",
        "SCHOOL / COLLEGE LAST STUDIED": school,
        "ENGLISH": "ENGLISH",
        "HSC ROLL NO./ DIPLOMA/DEGREE REGISTRATION NO.": f"{random.randint(10000000, 99999999)}",
        "HSC / DIPLOMA/ DEGREE MONTH & YEAR OF PASSING": "MAY 2026",
        "HSC / DIPLOMA/ DEGREE BOARD": board,
        "LAST TC NO.": f"TC/2026/{random.randint(100, 999)}",
        "LAST TC DATE": generate_admission_date(),
        "DISTRICT OF SCHOOL / COLLEGE LAST STUDIED": district.upper(),
        "E MAIL ID": email_clean,
        "HOSTELLER/DAY SCHOLAR": hosteller,
        "CUTOFF": cutoff,
        "ALLOTTED CATEGORY": community if seat_type == "GOVERNMENT" else "MANAGEMENT",
        "FIRST GRADUATE / PMSS": "YES" if random.random() < 0.22 else "NO",
        "FATHER'S E MAIL ID": father_email,
        "MOTHER'S E MAIL ID": mother_email,
        "FILE DUES": file_dues,
        "PARENTS E MAIL ID": father_email,
        # Enhanced Project Fields
        "STUDENT_ID": std_id,
        "DEPARTMENT": DEPARTMENT_MAP.get(branch, branch),
        "SEMESTER": 1,
        "CGPA": cgpa,
        "ATTENDANCE_PERCENTAGE": attendance,
        "TECHNICAL_SKILLS": skills_str,
        "PLACEMENT_ELIGIBILITY_STATUS": placement_status,
        "LIBRARY_DUES": "CLEAR" if random.random() < 0.85 else "1 Book Overdue",
        "LAB_CLEARANCE": "COMPLETED",
    }
    return record


def generate_all_sheets() -> Tuple[Dict[str, pd.DataFrame], pd.DataFrame]:
    """Generates all 12 sheets and returns dictionary of DataFrames and a consolidated DataFrame."""
    sheets_data: Dict[str, pd.DataFrame] = {}
    consolidated_list: List[Dict[str, Any]] = []
    global_counter = 1

    for sheet_name, count in SHEET_ROW_COUNTS.items():
        rows = []
        for i in range(1, count + 1):
            rec = generate_synthetic_record(branch=sheet_name, seq_num=i, global_id=global_counter)
            rows.append(rec)
            consolidated_list.append(rec)
            global_counter += 1
        df = pd.DataFrame(rows)
        sheets_data[sheet_name] = df
        print(f"Generated {len(df)} synthetic records for branch [{sheet_name}]")

    consolidated_df = pd.DataFrame(consolidated_list)
    return sheets_data, consolidated_df


def save_synthetic_dataset(sheets_data: Dict[str, pd.DataFrame], consolidated_df: pd.DataFrame):
    OUTPUT_EXCEL_LOCAL.parent.mkdir(parents=True, exist_ok=True)
    
    # 1. Save multi-sheet Excel in local workspace
    with pd.ExcelWriter(OUTPUT_EXCEL_LOCAL, engine="openpyxl") as writer:
        for sheet_name, df in sheets_data.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    print(f"Saved local multi-sheet Excel: {OUTPUT_EXCEL_LOCAL}")

    # 2. Save copy in user Downloads folder
    try:
        OUTPUT_EXCEL_DOWNLOADS.parent.mkdir(parents=True, exist_ok=True)
        with pd.ExcelWriter(OUTPUT_EXCEL_DOWNLOADS, engine="openpyxl") as writer:
            for sheet_name, df in sheets_data.items():
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        print(f"Saved user Downloads multi-sheet Excel: {OUTPUT_EXCEL_DOWNLOADS}")
    except Exception as exc:
        print(f"Note: Could not write directly to Downloads: {exc}")

    # 3. Save consolidated CSV for high-performance SQL ingestion
    consolidated_df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8")
    print(f"Saved consolidated CSV: {OUTPUT_CSV} ({len(consolidated_df)} total records)")


if __name__ == "__main__":
    sheets, consolidated = generate_all_sheets()
    save_synthetic_dataset(sheets, consolidated)
    print("\nSynthesis Completed Successfully!")
