import os
import re
import glob

PATTERNS = [
    r'(?i)api[_-]?key\s*=\s*[\'"][A-Za-z0-9_\-]{16,}[\'"]',
    r'(?i)secret[_-]?key\s*=\s*[\'"][A-Za-z0-9_\-]{16,}[\'"]',
    r'(?i)aws[_-]?access\s*=\s*[\'"][A-Za-z0-9_\-]{16,}[\'"]',
    r'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----',
    r'(?i)bearer\s+[A-Za-z0-9_\-\.]{30,}',
]

matches = []
for root, dirs, files in os.walk('.'):
    if any(ignore in root for ignore in ['.git', '.pytest_cache', '__pycache__', 'venv', 'env']):
        continue
    for f in files:
        if f.endswith(('.py', '.json', '.yaml', '.yml', '.env', '.txt', '.md', '.sh', '.ps1')):
            path = os.path.join(root, f)
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as fp:
                    content = fp.read()
                    for pat in PATTERNS:
                        m = re.findall(pat, content)
                        if m:
                            matches.append((path, pat, len(m)))
            except Exception:
                pass

print(f"Total potential secret pattern matches: {len(matches)}")
for p, pat, cnt in matches:
    print(f"  {p}: pattern '{pat}' ({cnt} matches)")

