import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import re
import time
import sys

if len(sys.argv) < 2:
    print("Usage: python3 download_gamefaqs_full_guide.py GAMEFAQS_GUIDE_URL")
    sys.exit(1)

START_URL = sys.argv[1].strip()

headers = {
    "User-Agent": "Mozilla/5.0"
}

def clean_filename(name):
    name = re.sub(r"[^a-zA-Z0-9_-]+", "_", name)
    return name.strip("_").lower()[:120]

def get_soup(url):
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()
    return BeautifulSoup(res.text, "html.parser")

print("Reading main guide page...")
main_soup = get_soup(START_URL)

title = main_soup.title.get_text(" ", strip=True) if main_soup.title else "gamefaqs_guide"
filename = clean_filename(title) + "_full.txt"

base_path = urlparse(START_URL).path.rstrip("/")

# collect guide section links
section_links = []

for a in main_soup.find_all("a", href=True):
    href = a["href"]
    full_url = urljoin(START_URL, href)
    parsed = urlparse(full_url)

    # keep only same guide URLs
    if parsed.netloc != urlparse(START_URL).netloc:
        continue

    if parsed.path.startswith(base_path):
        text = a.get_text(" ", strip=True)

        if full_url not in [u for u, _ in section_links]:
            section_links.append((full_url, text))

# Make sure intro page is first
if START_URL not in [u for u, _ in section_links]:
    section_links.insert(0, (START_URL, "Introduction"))

print(f"Found {len(section_links)} guide pages/sections")

all_text = []

for i, (url, link_title) in enumerate(section_links, start=1):
    print(f"[{i}/{len(section_links)}] Downloading: {link_title} - {url}")

    try:
        soup = get_soup(url)

        page_title = soup.find("h1") or soup.find("h2") or soup.find("h3")
        page_title_text = page_title.get_text(" ", strip=True) if page_title else link_title

        # remove scripts/styles
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()

        text = soup.get_text("\n", strip=True)

        all_text.append("\n\n" + "=" * 80)
        all_text.append(f"\nSECTION: {page_title_text}")
        all_text.append(f"\nURL: {url}")
        all_text.append("\n" + "=" * 80 + "\n")
        all_text.append(text)

        time.sleep(1)

    except Exception as e:
        print(f"Failed: {url}")
        print(e)

with open(filename, "w", encoding="utf-8") as f:
    f.write("\n".join(all_text))

print(f"\nSaved full guide as: {filename}")
