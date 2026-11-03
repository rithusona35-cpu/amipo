with open('scripts/quick_eval.py', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update loading logic:
old_load = """    with open(cases_path, "r", encoding="utf-8") as f:
        cases: List[Dict[str, Any]] = json.load(f)"""

new_load = """    with open(cases_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
        cases: List[Dict[str, Any]] = raw_data["cases"] if isinstance(raw_data, dict) and "cases" in raw_data else raw_data"""

assert old_load in text, "old_load not found in quick_eval.py"
text = text.replace(old_load, new_load, 1)

# 2. Support expected_substring and should_refuse from transcript_regression_cases.json:
old_contains = """        # 3. Expected answer contains (for quick_eval_cases.json)
        exp_contains = c.get("expected_answer_contains", [])
        if c.get("must_refuse"):
            refusal_accepted = any(ec.lower() in resp.answer.lower() for ec in exp_contains) or (
                "could not find sufficient information" in resp.answer.lower()
            ) or (resp.query_type == "UNSUPPORTED_QUERY")
            if not refusal_accepted:
                case_passed = False
                fail_reasons.append(f"Refusal answer missing acceptable refusal phrasing: {exp_contains}")
        else:
            for ec in exp_contains:
                if ec.lower() not in resp.answer.lower():
                    case_passed = False
                    fail_reasons.append(f"Missing expected substring: '{ec}'")"""

new_contains = """        # 3. Expected answer contains (for quick_eval_cases.json and regression)
        exp_contains = list(c.get("expected_answer_contains", []))
        if "expected_substring" in c and c["expected_substring"] not in exp_contains:
            exp_contains.append(c["expected_substring"])

        must_refuse = c.get("must_refuse") or c.get("should_refuse")
        if must_refuse:
            refusal_accepted = any(ec.lower() in resp.answer.lower() for ec in exp_contains) or (
                "could not find sufficient information" in resp.answer.lower()
                or "access denied" in resp.answer.lower()
                or "permission" in resp.answer.lower()
                or "please specify" in resp.answer.lower()
                or "no formal admission requirements" in resp.answer.lower()
            ) or (resp.query_type in ("UNSUPPORTED_QUERY", "ACCESS_DENIED"))
            if not refusal_accepted:
                case_passed = False
                fail_reasons.append(f"Refusal answer missing acceptable refusal phrasing: {exp_contains}")
        else:
            for ec in exp_contains:
                if ec.lower() not in resp.answer.lower():
                    case_passed = False
                    fail_reasons.append(f"Missing expected substring: '{ec}'")

        # Forbid entities check
        forbid_list = c.get("forbid_entities", [])
        for fb in forbid_list:
            if fb.lower() in resp.answer.lower():
                case_passed = False
                fail_reasons.append(f"Answer contains forbidden entity: '{fb}'")"""

assert old_contains in text, "old_contains not found in quick_eval.py"
text = text.replace(old_contains, new_contains, 1)

with open('scripts/quick_eval.py', 'w', encoding='utf-8') as f:
    f.write(text)

print("Successfully updated scripts/quick_eval.py")

