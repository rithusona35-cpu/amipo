import glob
import re

ext_urls = []
for p in glob.glob('app/**/*.py', recursive=True):
    with open(p, 'r', encoding='utf-8') as f:
        text = f.read()
        urls = re.findall(r'https?://[^\s\'\"]+', text)
        for u in urls:
            if not any(local in u for local in ['127.0.0.1', 'localhost', '0.0.0.0', 'example.com', 'schema.org']):
                ext_urls.append((p, u))
print(f"External URLs found in app: {len(ext_urls)}")
for p, u in ext_urls[:10]:
    print(f"  {p}: {u}")

