import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.llm.ollama_client import OllamaClient
client = OllamaClient()

prompt_test = """=== QUESTION ===
What package defines a Tier 1 dream company in the campus placement guidelines?

=== EVIDENCE BUNDLE ===

--- RETRIEVED DOCUMENT EVIDENCE ---
Evidence ID: [placement_policy:placement_policy_p1_c2]
Source: placement_policy.pdf | Section: 2. Company Categorization and Salary Tiers | Page: 1
Content: 2. Company Categorization and Salary Tiers: - Tier 1 (Dream Companies): Annual CTC greater than or equal to INR 12.0 Lakhs Per Annum (LPA). - Tier 2 (Core / Super-Specialized): Annual CTC between INR 7.0 LPA and 11.99 LPA. - Tier 3 (Mass Recruiters / Regular): Annual CTC below INR 7.0 LPA.

=== RESPONSE INSTRUCTIONS ===
Answer the question directly from the evidence above.
Recognize that "package", "CTC", and "salary" refer to the compensation amount.
Cite the Evidence ID in brackets, e.g. [placement_policy:placement_policy_p1_c2].
"""

sys_prompt = """You are an institutional Question-Answering assistant.
Provide factual answers strictly based on the evidence provided.
Every factual claim must cite its exact Evidence ID in brackets like [record_id].
Only reply "I could not find sufficient information in the available institutional data." if there is zero evidence related to the question.
"""

ans = client.generate(prompt=prompt_test, system=sys_prompt, temperature=0.0)
print("=== MODEL OUTPUT ===")
print(ans)
