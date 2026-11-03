"""Automated Playwright script to capture clean, high-resolution screenshots of the 5 scenarios.

Scenarios:
1. document_answer.png: Academic policy query with document source citations & highlights
2. database_answer.png: Student record query with database primary keys & highlights
3. hybrid_answer.png: Cross-domain query combining document policy and database record
4. refusal_answer.png: Access-denied refusal when student asks for another student's data
5. clarification_answer.png: Clarification prompt when guest asks personal-pronoun question
"""

import os
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUTPUT_DIR = Path("docs/screenshots")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

STREAMLIT_URL = "http://localhost:8501"


def wait_for_completion(page, initial_badges: int = 0, timeout_sec: int = 40):
    """Waits until Streamlit finishes generating and renders a new latency badge."""
    t0 = time.time()
    time.sleep(2)
    while time.time() - t0 < timeout_sec:
        spinner_count = page.locator(".stSpinner").count()
        current_badges = page.locator(".badge-latency").count()
        if current_badges > initial_badges and spinner_count == 0:
            time.sleep(2)  # Allow rendering to settle
            return True
        time.sleep(0.8)
    print(" [!] Warning: wait_for_completion timed out")
    return False


def run_scenario_capture():
    print("[*] Starting Playwright screenshot capture...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        page = context.new_page()

        def submit(query_text: str):
            initial_badges = page.locator(".badge-latency").count()
            chat_input = page.locator('textarea[data-testid="stChatInputTextArea"]')
            chat_input.wait_for(state="visible", timeout=15000)
            chat_input.fill(query_text)
            chat_input.press("Enter")
            print(f"[*] Submitted: '{query_text}'")
            wait_for_completion(page, initial_badges=initial_badges)

        # SCENARIO 1: Document Answer (Academic Policy)
        print("\n--- 1. Document Answer ---")
        page.goto(f"{STREAMLIT_URL}/?user=student_aarav&s=1", wait_until="networkidle")
        time.sleep(2)
        submit("What is the minimum attendance requirement to write end-semester exams according to regulations?")
        page.screenshot(path=str(OUTPUT_DIR / "document_answer.png"), full_page=False)
        print(" -> Captured docs/screenshots/document_answer.png")

        # SCENARIO 2: Database Answer (Staff asking for student record)
        print("\n--- 2. Database Answer ---")
        page.goto(f"{STREAMLIT_URL}/?user=staff_user&s=2", wait_until="networkidle")
        time.sleep(2)
        submit("What is the current attendance percentage for student STU005?")
        page.screenshot(path=str(OUTPUT_DIR / "database_answer.png"), full_page=False)
        print(" -> Captured docs/screenshots/database_answer.png")

        # SCENARIO 3: Hybrid Answer (Staff asking policy condonation on student STU005)
        print("\n--- 3. Hybrid Answer ---")
        page.goto(f"{STREAMLIT_URL}/?user=staff_user&s=3", wait_until="networkidle")
        time.sleep(2)
        submit("Can student STU005 get attendance condonation under institutional policy?")
        page.screenshot(path=str(OUTPUT_DIR / "hybrid_answer.png"), full_page=False)
        print(" -> Captured docs/screenshots/hybrid_answer.png")

        # SCENARIO 4: Refusal Answer (Aarav asking for Diya's record STU002 -> Access Denied)
        print("\n--- 4. Refusal Answer ---")
        page.goto(f"{STREAMLIT_URL}/?user=student_aarav&s=4", wait_until="networkidle")
        time.sleep(2)
        submit("What is the CGPA of student STU002?")
        page.screenshot(path=str(OUTPUT_DIR / "refusal_answer.png"), full_page=False)
        print(" -> Captured docs/screenshots/refusal_answer.png")

        # SCENARIO 5: Clarification Answer (Guest asking personal question without student ID)
        print("\n--- 5. Clarification Answer ---")
        page.goto(f"{STREAMLIT_URL}/?user=guest_user&s=5", wait_until="networkidle")
        time.sleep(2)
        submit("What is my attendance percentage?")
        page.screenshot(path=str(OUTPUT_DIR / "clarification_answer.png"), full_page=False)
        print(" -> Captured docs/screenshots/clarification_answer.png")

        browser.close()
        print("\n[+] All 5 scenarios captured with high visual fidelity!")


if __name__ == "__main__":
    run_scenario_capture()
