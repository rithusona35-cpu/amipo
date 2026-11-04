"""Supplementary placement dataset schemas and seed records (STEP PLACEMENT-DATA).

Defines supplementary ('supp_*') tables clearly distinguished from AMYPO data:
1. supp_module_catalog: Module catalog with skills_covered, titles, descriptions
2. supp_course_completions: Course completion tracking and status
3. supp_module_scores: Modular continuous assessment scores
4. supp_project_grades: Project grading and evaluative scores
5. supp_coding_challenges: Competitive coding platforms and performance
6. supp_skill_proficiency: Skill inventory with explicit skill_type (language, framework, tool, soft)
7. supp_project_experience: Project portfolio records and technology stack
8. supp_communication_ratings: Soft skills and communication rubrics

NOTE: All tables here are prefixed with 'supp_' and clearly flagged as supplementary
non-AMYPO data in docs/DATA_DICTIONARY.md.
"""

import logging
from pathlib import Path
import sqlite3
from typing import Dict, List, Optional

from app.core.skills import normalize_skill_name, get_skill_type
from app.database.init_db import get_db_connection

logger = logging.getLogger(__name__)

SUPP_MODULE_CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS supp_module_catalog (
    module_id TEXT PRIMARY KEY,
    module_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    department TEXT NOT NULL,
    credits INTEGER NOT NULL DEFAULT 3,
    skills_covered TEXT NOT NULL,
    duration_hours INTEGER NOT NULL DEFAULT 45
);
"""

SUPP_COURSE_COMPLETIONS_DDL = """
CREATE TABLE IF NOT EXISTS supp_course_completions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    course_code TEXT NOT NULL,
    course_name TEXT NOT NULL,
    credits_earned INTEGER NOT NULL,
    grade TEXT NOT NULL,
    completion_status TEXT NOT NULL CHECK(completion_status IN ('Completed', 'In Progress', 'Dropped', 'Exempted')),
    completion_date TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPP_MODULE_SCORES_DDL = """
CREATE TABLE IF NOT EXISTS supp_module_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    module_code TEXT NOT NULL,
    module_title TEXT NOT NULL,
    score REAL NOT NULL,
    max_score REAL NOT NULL DEFAULT 100.0,
    percentage REAL NOT NULL,
    assessment_date TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
    FOREIGN KEY (module_code) REFERENCES supp_module_catalog(module_code) ON DELETE CASCADE
);
"""

SUPP_PROJECT_GRADES_DDL = """
CREATE TABLE IF NOT EXISTS supp_project_grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    project_title TEXT NOT NULL,
    project_domain TEXT NOT NULL,
    grade TEXT NOT NULL,
    score_percentage REAL NOT NULL,
    semester INTEGER NOT NULL,
    evaluator TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPP_CODING_CHALLENGES_DDL = """
CREATE TABLE IF NOT EXISTS supp_coding_challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    handle TEXT NOT NULL,
    problems_solved INTEGER NOT NULL,
    rating INTEGER NOT NULL,
    percentile REAL NOT NULL,
    rank_tier TEXT NOT NULL,
    last_active_date TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPP_SKILL_PROFICIENCY_DDL = """
CREATE TABLE IF NOT EXISTS supp_skill_proficiency (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    skill_name TEXT NOT NULL,
    skill_type TEXT NOT NULL CHECK(skill_type IN ('language', 'framework', 'tool', 'soft')),
    proficiency_level TEXT NOT NULL CHECK(proficiency_level IN ('Beginner', 'Intermediate', 'Advanced', 'Expert')),
    proficiency_score INTEGER NOT NULL CHECK(proficiency_score BETWEEN 1 AND 4),
    years_experience REAL NOT NULL,
    verified INTEGER NOT NULL DEFAULT 1 CHECK(verified IN (0, 1)),
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPP_PROJECT_EXPERIENCE_DDL = """
CREATE TABLE IF NOT EXISTS supp_project_experience (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    project_name TEXT NOT NULL,
    domain TEXT NOT NULL,
    role TEXT NOT NULL,
    duration_weeks INTEGER NOT NULL,
    technologies_used TEXT NOT NULL,
    description TEXT NOT NULL,
    github_url TEXT,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPP_COMMUNICATION_RATINGS_DDL = """
CREATE TABLE IF NOT EXISTS supp_communication_ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    verbal_score REAL NOT NULL CHECK(verbal_score BETWEEN 0.0 AND 10.0),
    written_score REAL NOT NULL CHECK(written_score BETWEEN 0.0 AND 10.0),
    presentation_score REAL NOT NULL CHECK(presentation_score BETWEEN 0.0 AND 10.0),
    overall_rating REAL NOT NULL CHECK(overall_rating BETWEEN 0.0 AND 10.0),
    evaluator TEXT NOT NULL,
    evaluation_date TEXT NOT NULL,
    FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
"""

SUPPLEMENTARY_DDL_LIST = [
    SUPP_MODULE_CATALOG_DDL,
    SUPP_COURSE_COMPLETIONS_DDL,
    SUPP_MODULE_SCORES_DDL,
    SUPP_PROJECT_GRADES_DDL,
    SUPP_CODING_CHALLENGES_DDL,
    SUPP_SKILL_PROFICIENCY_DDL,
    SUPP_PROJECT_EXPERIENCE_DDL,
    SUPP_COMMUNICATION_RATINGS_DDL,
]


# Realistic Institutional Module Catalog
SAMPLE_MODULE_CATALOG = [
    (
        "MOD_CS_01",
        "CS-MOD-01",
        "Container Fundamentals and Docker",
        "Core container architecture, image optimization, multi-stage Dockerfiles, volumes, and network isolation.",
        "Computer Science",
        3,
        "Docker, Containers, Linux, DevOps",
        45,
    ),
    (
        "MOD_CS_02",
        "CS-MOD-02",
        "Cloud Container Orchestration with Kubernetes",
        "Cluster setup, Pods, Deployments, Services, Helm charts, ingress controllers, and autoscaling.",
        "Computer Science",
        4,
        "Kubernetes, K8s, Cloud, DevOps, Orchestration",
        60,
    ),
    (
        "MOD_CS_03",
        "CS-MOD-03",
        "Modern Web Engineering with React & TypeScript",
        "Single-page application architecture, state management with Redux/Zustand, TypeScript typing, and REST integration.",
        "Computer Science",
        3,
        "React, JavaScript, TypeScript, Frontend, Web",
        45,
    ),
    (
        "MOD_CS_04",
        "CS-MOD-04",
        "Advanced Database Systems and PostgreSQL",
        "Relational query optimization, indexing strategies, ACID guarantees, EXPLAIN query planning, and PostgreSQL administration.",
        "Computer Science",
        3,
        "PostgreSQL, SQL, Databases, Query Optimization",
        45,
    ),
    (
        "MOD_CS_05",
        "CS-MOD-05",
        "Python for Systems Engineering & Machine Learning",
        "Advanced Python paradigms, asynchronous concurrency, NumPy, pandas data pipelines, and scikit-learn models.",
        "Computer Science",
        4,
        "Python, Machine Learning, Data Science, Scripting",
        60,
    ),
    (
        "MOD_CS_06",
        "CS-MOD-06",
        "Deep Learning and Neural Architectures",
        "PyTorch workflows, convolutional networks, transformers, attention mechanisms, and model fine-tuning.",
        "Computer Science",
        4,
        "Deep Learning, PyTorch, Artificial Intelligence, Neural Networks",
        60,
    ),
    (
        "MOD_IT_01",
        "IT-MOD-01",
        "Backend Architecture with Node.js and Microservices",
        "REST APIs, asynchronous I/O, event-driven message brokers, caching with Redis, and authentication.",
        "Information Technology",
        3,
        "Node.js, JavaScript, Microservices, Backend, Redis",
        45,
    ),
    (
        "MOD_IT_02",
        "IT-MOD-02",
        "Cloud Infrastructure on AWS and Terraform",
        "AWS VPC, EC2, S3, IAM policies, Infrastructure as Code using Terraform, and CI/CD pipelines.",
        "Information Technology",
        3,
        "AWS, Cloud, Terraform, DevOps, Infrastructure",
        45,
    ),
    (
        "MOD_EC_01",
        "EC-MOD-01",
        "Embedded Systems and ARM Microcontrollers",
        "Embedded C/C++, RTOS concepts, GPIO, UART, SPI protocols, and sensor interfacing on ARM Cortex.",
        "Electronics",
        3,
        "C++, Embedded Systems, Microcontrollers, RTOS",
        45,
    ),
    (
        "MOD_ME_01",
        "ME-MOD-01",
        "Robotics Automation and CAD/CAM Studio",
        "Kinematics modeling, ROS middleware, automated manufacturing, and SolidWorks CAD modeling.",
        "Mechanical",
        3,
        "Robotics, CAD, Automation, Python, ROS",
        45,
    ),
    (
        "MOD_GEN_01",
        "GEN-MOD-01",
        "Professional Communication and Corporate Presentation",
        "Executive technical communication, cross-functional collaboration, presentation delivery, and interview articulation.",
        "General",
        2,
        "Communication, Presentation, Leadership, Soft Skills",
        30,
    ),
]


def populate_supplementary_tables(db_path: Optional[Path | str] = None) -> Dict[str, int]:
    """Initializes supplementary tables and loads realistic sample data."""
    conn = get_db_connection(db_path)
    counts: Dict[str, int] = {}
    try:
        with conn:
            # 1. Execute DDL
            for ddl in SUPPLEMENTARY_DDL_LIST:
                conn.execute(ddl)

            # 2. Seed Module Catalog
            conn.executemany(
                """
                INSERT INTO supp_module_catalog (
                    module_id, module_code, title, description, department, credits, skills_covered, duration_hours
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(module_id) DO UPDATE SET
                    module_code=excluded.module_code,
                    title=excluded.title,
                    description=excluded.description,
                    department=excluded.department,
                    credits=excluded.credits,
                    skills_covered=excluded.skills_covered,
                    duration_hours=excluded.duration_hours;
                """,
                SAMPLE_MODULE_CATALOG,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_module_catalog")
            counts["supp_module_catalog"] = cur.fetchone()[0]

            # 3. Seed Course Completions (Realistic rows for existing students STU001 - STU016)
            completions = [
                ("STU001", "CS101", "Introduction to Computing", 4, "S", "Completed", "2024-05-15"),
                ("STU001", "CS201", "Data Structures and Algorithms", 4, "S", "Completed", "2024-11-20"),
                ("STU001", "CS301", "Database Management Systems", 4, "A", "Completed", "2025-05-12"),
                ("STU002", "CS101", "Introduction to Computing", 4, "A", "Completed", "2024-05-15"),
                ("STU002", "CS201", "Data Structures and Algorithms", 4, "A", "Completed", "2024-11-20"),
                ("STU002", "CS301", "Database Management Systems", 4, "B", "Completed", "2025-05-12"),
                ("STU003", "IT201", "Object Oriented Programming", 4, "B", "Completed", "2024-11-20"),
                ("STU003", "IT301", "Web Technologies", 4, "A", "Completed", "2025-05-12"),
                ("STU004", "CS201", "Data Structures and Algorithms", 4, "S", "Completed", "2024-11-20"),
                ("STU004", "CS305", "Cloud Computing and DevOps", 3, "S", "Completed", "2025-05-12"),
                ("STU005", "EC301", "Signals and Systems", 4, "C", "Completed", "2025-05-12"),
                ("STU006", "IT301", "Web Technologies", 4, "A", "Completed", "2025-05-12"),
                ("STU007", "ME201", "Fluid Mechanics", 4, "B", "Completed", "2024-11-20"),
                ("STU008", "CS201", "Data Structures and Algorithms", 4, "A", "Completed", "2025-05-12"),
                ("STU009", "EC302", "Microprocessors and Microcontrollers", 4, "D", "Completed", "2025-05-12"),
                ("STU010", "CS301", "Database Management Systems", 4, "B", "Completed", "2025-05-12"),
            ]
            conn.execute("DELETE FROM supp_course_completions;")
            conn.executemany(
                """
                INSERT INTO supp_course_completions (
                    student_id, course_code, course_name, credits_earned, grade, completion_status, completion_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                completions,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_course_completions")
            counts["supp_course_completions"] = cur.fetchone()[0]

            # 4. Seed Module Scores
            mod_scores = [
                ("STU001", "CS-MOD-01", "Container Fundamentals and Docker", 94.5, 100.0, 94.5, "2025-08-10"),
                ("STU001", "CS-MOD-02", "Cloud Container Orchestration with Kubernetes", 92.0, 100.0, 92.0, "2025-09-15"),
                ("STU001", "CS-MOD-05", "Python for Systems Engineering & Machine Learning", 96.0, 100.0, 96.0, "2025-10-05"),
                ("STU002", "CS-MOD-03", "Modern Web Engineering with React & TypeScript", 88.0, 100.0, 88.0, "2025-08-10"),
                ("STU002", "CS-MOD-04", "Advanced Database Systems and PostgreSQL", 85.5, 100.0, 85.5, "2025-09-15"),
                ("STU003", "IT-MOD-01", "Backend Architecture with Node.js and Microservices", 82.0, 100.0, 82.0, "2025-08-20"),
                ("STU003", "CS-MOD-03", "Modern Web Engineering with React & TypeScript", 84.5, 100.0, 84.5, "2025-09-22"),
                ("STU004", "CS-MOD-05", "Python for Systems Engineering & Machine Learning", 95.0, 100.0, 95.0, "2025-08-15"),
                ("STU004", "CS-MOD-06", "Deep Learning and Neural Architectures", 91.5, 100.0, 91.5, "2025-09-30"),
                ("STU005", "EC-MOD-01", "Embedded Systems and ARM Microcontrollers", 74.0, 100.0, 74.0, "2025-08-18"),
                ("STU006", "IT-MOD-02", "Cloud Infrastructure on AWS and Terraform", 87.0, 100.0, 87.0, "2025-09-12"),
                ("STU007", "ME-MOD-01", "Robotics Automation and CAD/CAM Studio", 78.5, 100.0, 78.5, "2025-08-25"),
                ("STU008", "CS-MOD-01", "Container Fundamentals and Docker", 89.0, 100.0, 89.0, "2025-09-10"),
                ("STU010", "CS-MOD-04", "Advanced Database Systems and PostgreSQL", 80.0, 100.0, 80.0, "2025-08-15"),
            ]
            conn.execute("DELETE FROM supp_module_scores;")
            conn.executemany(
                """
                INSERT INTO supp_module_scores (
                    student_id, module_code, module_title, score, max_score, percentage, assessment_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                mod_scores,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_module_scores")
            counts["supp_module_scores"] = cur.fetchone()[0]

            # 5. Seed Project Grades
            proj_grades = [
                ("STU001", "Distributed Observability Pipeline", "Cloud / Systems", "S", 96.0, 5, "Dr. Priya Sharma"),
                ("STU002", "FinTech Microservices Platform", "Enterprise Systems", "A", 89.5, 5, "Dr. Rajesh Dean"),
                ("STU003", "Fullstack Telehealth Dashboard", "Web Applications", "B", 81.0, 5, "Prof. K. Raman"),
                ("STU004", "Multimodal Medical Imaging Segmentation", "Computer Vision", "S", 95.0, 5, "Dr. Priya Sharma"),
                ("STU005", "Smart IoT Energy Grid Monitor", "Embedded Systems", "C", 72.0, 5, "Dr. S. Venkatesh"),
                ("STU006", "Event-Driven Supply Chain Tracker", "Cloud & Web", "A", 87.0, 5, "Prof. K. Raman"),
                ("STU007", "Autonomous Robotic Manipulator Arm", "Robotics", "B", 79.0, 5, "Dr. M. Suresh"),
                ("STU008", "High-Throughput Key-Value Store", "Systems Engineering", "A", 91.0, 4, "Dr. Rajesh Dean"),
                ("STU009", "Digital Signal Filtering System", "Signal Processing", "C", 68.0, 5, "Dr. S. Venkatesh"),
                ("STU010", "E-Commerce Recommendation Engine", "Data Science", "B", 82.5, 5, "Dr. Priya Sharma"),
            ]
            conn.execute("DELETE FROM supp_project_grades;")
            conn.executemany(
                """
                INSERT INTO supp_project_grades (
                    student_id, project_title, project_domain, grade, score_percentage, semester, evaluator
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                proj_grades,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_project_grades")
            counts["supp_project_grades"] = cur.fetchone()[0]

            # 6. Seed Coding Challenge Performance
            coding_rows = [
                ("STU001", "LeetCode", "aarav_s", 680, 2150, 97.5, "Guardian", "2026-02-15"),
                ("STU001", "CodeChef", "aarav_s", 180, 2020, 96.0, "5-Star", "2026-01-28"),
                ("STU002", "LeetCode", "priya_p", 450, 1860, 89.0, "Knight", "2026-02-10"),
                ("STU003", "HackerRank", "rohan_v", 220, 1680, 78.0, "Gold", "2026-02-05"),
                ("STU004", "LeetCode", "ananya_i", 620, 2080, 95.5, "Guardian", "2026-02-18"),
                ("STU005", "HackerRank", "vikram_s", 110, 1420, 55.0, "Silver", "2026-01-15"),
                ("STU006", "LeetCode", "sneha_r", 390, 1780, 84.5, "Knight", "2026-02-12"),
                ("STU007", "HackerRank", "aditya_j", 140, 1500, 62.0, "Bronze", "2026-01-20"),
                ("STU008", "LeetCode", "diya_n", 510, 1920, 91.0, "Knight", "2026-02-14"),
                ("STU009", "CodeChef", "karan_m", 90, 1380, 48.0, "2-Star", "2026-01-10"),
                ("STU010", "LeetCode", "ishita_r", 280, 1640, 74.0, "Gold", "2026-02-01"),
            ]
            conn.execute("DELETE FROM supp_coding_challenges;")
            conn.executemany(
                """
                INSERT INTO supp_coding_challenges (
                    student_id, platform, handle, problems_solved, rating, percentile, rank_tier, last_active_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                coding_rows,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_coding_challenges")
            counts["supp_coding_challenges"] = cur.fetchone()[0]

            # 7. Seed Skill Proficiency with skill_type (language, framework, tool, soft)
            # Enriched from baseline student_skills plus full typing and proficiency
            skill_records = [
                # STU001
                ("STU001", "Python", "language", "Expert", 4, 3.5, 1),
                ("STU001", "SQL", "language", "Advanced", 3, 2.5, 1),
                ("STU001", "Machine Learning", "tool", "Advanced", 3, 2.0, 1),
                ("STU001", "Docker", "tool", "Advanced", 3, 2.0, 1),
                ("STU001", "Kubernetes", "tool", "Intermediate", 2, 1.5, 1),
                ("STU001", "Communication", "soft", "Advanced", 3, 3.0, 1),
                # STU002
                ("STU002", "Java", "language", "Advanced", 3, 2.5, 1),
                ("STU002", "Spring Boot", "framework", "Advanced", 3, 2.0, 1),
                ("STU002", "SQL", "language", "Advanced", 3, 2.0, 1),
                ("STU002", "Docker", "tool", "Intermediate", 2, 1.0, 1),
                ("STU002", "Presentation", "soft", "Intermediate", 2, 2.0, 1),
                # STU003
                ("STU003", "React", "framework", "Intermediate", 2, 1.5, 1),
                ("STU003", "Node.js", "framework", "Intermediate", 2, 1.5, 1),
                ("STU003", "JavaScript", "language", "Intermediate", 2, 2.0, 1),
                ("STU003", "Teamwork", "soft", "Advanced", 3, 2.5, 1),
                # STU004
                ("STU004", "Python", "language", "Expert", 4, 3.0, 1),
                ("STU004", "PyTorch", "framework", "Advanced", 3, 2.5, 1),
                ("STU004", "Deep Learning", "tool", "Advanced", 3, 2.0, 1),
                ("STU004", "Communication", "soft", "Expert", 4, 3.0, 1),
                # STU005
                ("STU005", "C++", "language", "Intermediate", 2, 1.5, 1),
                ("STU005", "Embedded Systems", "tool", "Intermediate", 2, 1.5, 1),
                ("STU005", "Problem Solving", "soft", "Intermediate", 2, 2.0, 1),
                # STU006
                ("STU006", "JavaScript", "language", "Advanced", 3, 2.5, 1),
                ("STU006", "React", "framework", "Advanced", 3, 2.0, 1),
                ("STU006", "AWS", "tool", "Intermediate", 2, 1.5, 1),
                ("STU006", "Leadership", "soft", "Advanced", 3, 2.5, 1),
                # STU007
                ("STU007", "Python", "language", "Intermediate", 2, 1.5, 1),
                ("STU007", "Robotics", "tool", "Intermediate", 2, 1.5, 1),
                ("STU007", "Teamwork", "soft", "Intermediate", 2, 2.0, 1),
                # STU008
                ("STU008", "C++", "language", "Advanced", 3, 2.0, 1),
                ("STU008", "Python", "language", "Advanced", 3, 2.0, 1),
                ("STU008", "Docker", "tool", "Intermediate", 2, 1.0, 1),
                ("STU008", "Communication", "soft", "Advanced", 3, 2.5, 1),
                # STU009
                ("STU009", "C", "language", "Intermediate", 2, 1.0, 1),
                ("STU009", "Problem Solving", "soft", "Beginner", 1, 1.0, 1),
                # STU010
                ("STU010", "Python", "language", "Intermediate", 2, 1.5, 1),
                ("STU010", "SQL", "language", "Intermediate", 2, 1.5, 1),
                ("STU010", "PostgreSQL", "tool", "Intermediate", 2, 1.0, 1),
                ("STU010", "Presentation", "soft", "Intermediate", 2, 1.5, 1),
            ]
            conn.execute("DELETE FROM supp_skill_proficiency;")
            conn.executemany(
                """
                INSERT INTO supp_skill_proficiency (
                    student_id, skill_name, skill_type, proficiency_level, proficiency_score, years_experience, verified
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                skill_records,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_skill_proficiency")
            counts["supp_skill_proficiency"] = cur.fetchone()[0]

            # 8. Seed Project Experience
            proj_exp = [
                (
                    "STU001",
                    "Telemetry Collector Daemon",
                    "Cloud Infrastructure",
                    "Lead Developer",
                    12,
                    "Python, Docker, Kubernetes, Prometheus",
                    "Built high-throughput distributed metrics daemon collecting node telemetry across 50 simulated server instances.",
                    "https://github.com/institution-showcase/telemetry-daemon",
                ),
                (
                    "STU002",
                    "Banking Ledger Service",
                    "Fintech",
                    "Backend Engineer",
                    10,
                    "Java, Spring Boot, PostgreSQL, Docker",
                    "Designed idempotent payment reconciliation service processing double-entry ledger transactions.",
                    "https://github.com/institution-showcase/ledger-service",
                ),
                (
                    "STU003",
                    "Campus Clinic Appointment Portal",
                    "Web & Healthcare",
                    "Fullstack Developer",
                    8,
                    "React, Node.js, Express, MongoDB",
                    "Implemented responsive student portal for booking clinical consultations with automated SMS reminders.",
                    "https://github.com/institution-showcase/clinic-portal",
                ),
                (
                    "STU004",
                    "Retinal Disease Classifier",
                    "AI / Healthcare",
                    "ML Research Intern",
                    14,
                    "Python, PyTorch, OpenCV, CUDA",
                    "Trained Vision Transformer reaching 94.2% AUC for detecting diabetic retinopathy in optical scans.",
                    "https://github.com/institution-showcase/retina-vit",
                ),
                (
                    "STU005",
                    "Automated Campus Weather Station",
                    "IoT & Embedded",
                    "Firmware Developer",
                    8,
                    "C++, FreeRTOS, ESP32, MQTT",
                    "Engineered solar-powered environmental monitor broadcasting barometric and particulate readings over LoRaWAN.",
                    "https://github.com/institution-showcase/weather-station",
                ),
                (
                    "STU006",
                    "Realtime Collaboration Whiteboard",
                    "Web Systems",
                    "Frontend Lead",
                    10,
                    "React, TypeScript, WebSocket, AWS S3",
                    "Created canvas-based peer-to-peer sketchpad supporting concurrent multi-user vector drawing.",
                    "https://github.com/institution-showcase/collab-board",
                ),
                (
                    "STU007",
                    "Payload Gripper Mechanism",
                    "Robotics",
                    "Mechanical Designer",
                    8,
                    "SolidWorks, ROS, Python, 3D Printing",
                    "Synthesized 4-bar linkage gripper capable of grasping compliant fragile components without slippage.",
                    "https://github.com/institution-showcase/payload-gripper",
                ),
                (
                    "STU008",
                    "Fast In-Memory LRU Cache",
                    "Systems Software",
                    "Core Developer",
                    6,
                    "C++, CMake, Google Benchmark",
                    "Authored lock-free concurrency-safe key-value cache achieving 1.8M operations per second.",
                    "https://github.com/institution-showcase/lru-fast",
                ),
                (
                    "STU010",
                    "Customer Sentiment Analyzer",
                    "Data Analytics",
                    "Data Analyst",
                    8,
                    "Python, SQL, PostgreSQL, Streamlit",
                    "Constructed analytical dashboard visualizing product reviews and customer feedback sentiment scores.",
                    "https://github.com/institution-showcase/sentiment-dash",
                ),
            ]
            conn.execute("DELETE FROM supp_project_experience;")
            conn.executemany(
                """
                INSERT INTO supp_project_experience (
                    student_id, project_name, domain, role, duration_weeks, technologies_used, description, github_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                proj_exp,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_project_experience")
            counts["supp_project_experience"] = cur.fetchone()[0]

            # 9. Seed Communication Ratings (Rubric scores out of 10.0)
            comm_ratings = [
                ("STU001", 9.2, 9.0, 9.4, 9.2, "Dr. Priya Sharma", "2026-01-20"),
                ("STU002", 8.4, 8.6, 8.2, 8.4, "Placement Cell Panel", "2026-01-22"),
                ("STU003", 7.8, 8.0, 7.6, 7.8, "Placement Cell Panel", "2026-01-22"),
                ("STU004", 9.5, 9.6, 9.4, 9.5, "Dr. Rajesh Dean", "2026-01-20"),
                ("STU005", 6.8, 7.0, 6.6, 6.8, "Placement Cell Panel", "2026-01-23"),
                ("STU006", 8.8, 8.5, 9.0, 8.8, "Placement Cell Panel", "2026-01-23"),
                ("STU007", 7.2, 7.4, 7.0, 7.2, "Prof. K. Raman", "2026-01-24"),
                ("STU008", 8.6, 8.8, 8.4, 8.6, "Placement Cell Panel", "2026-01-24"),
                ("STU009", 6.2, 6.4, 6.0, 6.2, "Placement Cell Panel", "2026-01-25"),
                ("STU010", 7.6, 7.8, 7.5, 7.6, "Placement Cell Panel", "2026-01-25"),
            ]
            conn.execute("DELETE FROM supp_communication_ratings;")
            conn.executemany(
                """
                INSERT INTO supp_communication_ratings (
                    student_id, verbal_score, written_score, presentation_score, overall_rating, evaluator, evaluation_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                comm_ratings,
            )
            cur = conn.execute("SELECT COUNT(*) FROM supp_communication_ratings")
            counts["supp_communication_ratings"] = cur.fetchone()[0]

    finally:
        conn.close()

    logger.info("Successfully populated supplementary placement tables: %s", counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Populating supplementary placement data...")
    res = populate_supplementary_tables()
    for tbl, count in res.items():
        logger.info(f"  [+] {tbl}: {count} rows")
    logger.info("Completed supplementary data seeding.")
