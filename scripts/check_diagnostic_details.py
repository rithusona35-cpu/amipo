import re

log_path = r"logs/diagnostic.log"
with open(log_path, "r", encoding="utf-8") as f:
    text = f.read()

pattern = re.compile(r'--- \[\d+/\d+\] Case (\w+) \(([^\)]+)\) ---\nQuery: "([^"]+)"\nExpected IDs: ([^\n]+)\nFirst Relevant Rank: ([^\n]+)')
matches = pattern.findall(text)

print(f"Total parsed query reports: {len(matches)}")
for cid, cat, q, exp, rank in matches:
    if "MISSING" in rank or (">" in rank) or int(rank.split()[0]) >= 3:
        print(f"{cid:<6} | {cat:<22} | Rank: {rank:<25} | Q: {q[:40]} | Exp: {exp}")

