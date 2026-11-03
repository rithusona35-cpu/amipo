import re

log_path = r"C:\Users\AnbuRithu\.gemini\antigravity\brain\fba98818-ead1-4b42-b0fe-b3f02686a02d\.system_generated\steps\33310\output.txt"
with open(log_path, "r", encoding="utf-8") as f:
    text = f.read()

pattern = re.compile(r'--- \[\d+/\d+\] Case (\w+) \(([^\)]+)\) ---\nQuery: "([^"]+)"\nExpected IDs: ([^\n]+)\nFirst Relevant Rank: ([^\n]+)')
matches = pattern.findall(text)

print(f"Total parsed query reports: {len(matches)}")
for cid, cat, q, exp, rank in matches:
    if "MISSING" in rank or (">" in rank) or int(rank.split()[0]) >= 3:
        print(f"{cid:<6} | {cat:<22} | Rank: {rank:<25} | Q: {q[:40]} | Exp: {exp}")

