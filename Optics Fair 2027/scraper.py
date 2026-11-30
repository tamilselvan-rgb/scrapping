from __future__ import annotations

import csv
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

LIST_URL = "https://opticsfair.in/exhibitor-list"
OUT = Path(__file__).parent
FIELDS = [
    "exhibitor_name", "domain", "contact_number", "mail",
    "location", "country",
]
BAD_DOMAINS = (
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "youtube.com", "wikipedia.org", "yellowpages.com", "yelp.com",
)
SERPER_DISABLED = False


def root_domain(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not value.startswith(("http://", "https://")):
        value = "https://" + value
    host = (urlparse(value).hostname or "").lower().removeprefix("www.")
    if not host or any(host == bad or host.endswith("." + bad) for bad in BAD_DOMAINS):
        return ""
    return host


def serper_domain(session: requests.Session, company: str, location: str) -> str:
    global SERPER_DISABLED
    key = os.getenv("SERPER_API_KEY", "")
    if not key or SERPER_DISABLED:
        return ""
    try:
        response = session.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": key, "Content-Type": "application/json"},
            json={"q": f'"{company}" official website {location}', "num": 5},
            timeout=30,
        )
        if response.status_code in (401, 402, 403, 429):
            print(f"Serper unavailable ({response.status_code}); leaving remaining domains blank")
            SERPER_DISABLED = True
            return ""
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError):
        return ""
    kg = data.get("knowledgeGraph", {})
    candidate = kg.get("website", "")
    if candidate:
        found = root_domain(candidate)
        if found:
            return found
    for result in data.get("organic", []):
        found = root_domain(result.get("link", ""))
        if found:
            return found
    return ""


def main() -> None:
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; exhibitor research)"
    response = session.get(LIST_URL, timeout=60)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser")
    names = list(dict.fromkeys(
        node.get_text(" ", strip=True)
        for node in soup.select(".audience-chip")
        if node.get_text(" ", strip=True)
    ))
    records = []
    fallback_enabled = True
    for index, name in enumerate(names, 1):
        domain = ""
        if fallback_enabled:
            domain = serper_domain(session, name, "New Delhi India")
            time.sleep(0.1)
        records.append({
            "exhibitor_name": name,
            "domain": domain,
            "contact_number": "",
            "mail": "",
            "location": "Bharat Mandapam, Hall 1, New Delhi",
            "country": "India",
        })
        if index % 25 == 0:
            print(f"Processed {index}/{len(names)} exhibitors")
    records.sort(key=lambda row: row["exhibitor_name"].casefold())
    with (OUT / "OPTICS_FAIR_2027_exhibitors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    (OUT / "OPTICS_FAIR_2027_exhibitors.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(records)} exhibitors; "
          f"{sum(bool(row['domain']) for row in records)} domains found")


if __name__ == "__main__":
    # Load the workspace .env without adding a dependency.
    env_path = Path(__file__).parents[1] / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
            if match and match.group(1) not in os.environ:
                os.environ[match.group(1)] = match.group(2).strip("\"'")
    main()
