from bs4 import BeautifulSoup
import sys
import re
from pathlib import Path

if len(sys.argv) < 2:
    print("Usage: python3 html_to_guide_txt.py saved_guide.html")
    sys.exit(1)

input_file = Path(sys.argv[1])

if not input_file.exists():
    print(f"File not found: {input_file}")
    sys.exit(1)

output_file = input_file.with_suffix(".txt")

with open(input_file, "r", encoding="utf-8", errors="ignore") as f:
    soup = BeautifulSoup(f.read(), "html.parser")

# Remove junk
for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "iframe"]):
    tag.decompose()

# Try to focus on guide content if possible
main_content = (
    soup.find("div", class_=re.compile("faq|guide|content", re.I))
    or soup.find("main")
    or soup.body
    or soup
)

text = main_content.get_text("\n", strip=True)

# Clean excessive blank lines
lines = []
for line in text.splitlines():
    line = line.strip()
    if line:
        lines.append(line)

clean_text = "\n".join(lines)

with open(output_file, "w", encoding="utf-8") as f:
    f.write(clean_text)

print(f"Saved: {output_file}")
