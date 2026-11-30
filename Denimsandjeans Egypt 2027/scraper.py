from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = "https://egypt.denimsandjeans.com/exhibitor-list.php"
OUT = Path(__file__).parent
FIELDS = [
    "exhibitor_name", "domain", "contact_number", "mail",
    "location", "country", "category", "description",
]


def main() -> None:
    response = requests.get(
        URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/131 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Referer": "https://egypt.denimsandjeans.com/",
        },
        timeout=60,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")
    tab = soup.select_one("#tabs-1")
    if tab is None:
        raise RuntimeError("The 2027 exhibitor tab (#tabs-1) was not found")

    descriptions: dict[str, str] = {}
    script_text = "\n".join(
        script.get_text() for script in soup.find_all("script")
        if "exhibitorDescriptions" in script.get_text()
    )
    match = re.search(
        r"var\s+exhibitorDescriptions\s*=\s*(\{.*?\});\s*var\s+modal",
        script_text,
        re.S,
    )
    if match:
        descriptions = json.loads(match.group(1))

    records = []
    for listing in tab.select("ul.list"):
        cells = [cell.get_text(" ", strip=True) for cell in listing.select("li h5")]
        if not cells:
            continue
        link = listing.select_one("a[data-company]")
        key = link.get("data-company", "") if link else cells[0]
        records.append({
            "exhibitor_name": cells[0],
            "domain": "",
            "contact_number": "",
            "mail": "",
            "location": "Egypt",
            "country": cells[1] if len(cells) > 1 else "",
            "category": cells[2] if len(cells) > 2 else "",
            "description": descriptions.get(key, ""),
        })

    with (OUT / "DENIMSANDJEANS_EGYPT_2027_exhibitors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    (OUT / "DENIMSANDJEANS_EGYPT_2027_exhibitors.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(records)} exhibitors; "
          f"{sum(bool(row['description']) for row in records)} descriptions")


if __name__ == "__main__":
    main()
