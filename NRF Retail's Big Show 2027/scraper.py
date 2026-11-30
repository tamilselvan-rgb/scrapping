from __future__ import annotations

import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

OUT = Path(__file__).parent
CARD_SOURCE = OUT / "nrf_cards.json"
BASE = "https://nrfbigshow.nrf.com"
FIELDS = [
    "exhibitor_name", "domain", "contact_number", "mail",
    "location", "country", "booth", "description", "profile_url",
]
EXCLUDED_HOSTS = {
    "nrfbigshow.nrf.com", "nrf.com", "nrffoundation.org",
    "sponsorship.nrf.com", "account.nrf.com", "bigshow27.mapyourshow.com",
}


def root_domain(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if not host or host in EXCLUDED_HOSTS or host.endswith(".nrf.com"):
        return ""
    return host


def profile_data(card: dict) -> dict:
    profile_url = card["profile"]
    website = ""
    phone = ""
    mail = ""
    location = ""
    country = ""
    try:
        response = None
        for attempt in range(3):
            try:
                response = requests.get(
                    profile_url,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; exhibitor research)"},
                    timeout=30,
                )
                response.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(1.0 + attempt)
        soup = BeautifulSoup(response.text, "html.parser")
        for anchor in soup.select("a[href^='mailto:']"):
            candidate = anchor["href"].removeprefix("mailto:").split("?", 1)[0]
            if candidate and not candidate.lower().endswith("@nrf.com"):
                mail = candidate
                break
        for anchor in soup.select("a[href^='tel:']"):
            phone = anchor["href"].removeprefix("tel:")
            if phone:
                break
        for anchor in soup.select("a[href^='http']"):
            candidate = root_domain(anchor["href"])
            if candidate:
                website = candidate
                break
        # The profile's rendered address is captured without including
        # navigation/footer text.
        address = soup.select_one("[class*='address'], address")
        if address:
            location = re.sub(r"\s+", " ", address.get_text(" ", strip=True))
            country_match = re.search(
                r"(United States|Canada|Mexico|United Kingdom|Australia|"
                r"Germany|France|China|India|Japan|Singapore|Brazil|Italy|"
                r"Spain|Netherlands|South Korea|Taiwan)\s*$",
                location,
                re.I,
            )
            country = country_match.group(1) if country_match else ""
    except requests.RequestException as exc:
        print(f"Profile failed: {card.get('name', profile_url)} ({exc})")
    return {
        "exhibitor_name": card["name"],
        "domain": website,
        "contact_number": phone,
        "mail": mail,
        "location": location,
        "country": country,
        "booth": card.get("booth", ""),
        "description": card.get("description", ""),
        "profile_url": profile_url,
    }


def main() -> None:
    cards = json.loads(CARD_SOURCE.read_text(encoding="utf-8"))
    unique = {card["profile"]: card for card in cards if card.get("profile")}
    records = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        jobs = [executor.submit(profile_data, card) for card in unique.values()]
        for index, job in enumerate(as_completed(jobs), 1):
            records.append(job.result())
            if index % 100 == 0:
                print(f"Visited {index}/{len(jobs)} profiles")
    records.sort(key=lambda row: row["exhibitor_name"].casefold())
    with (OUT / "NRF_RETAILS_BIG_SHOW_2027_exhibitors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    (OUT / "NRF_RETAILS_BIG_SHOW_2027_exhibitors.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(records)} exhibitors; "
          f"{sum(bool(row['domain']) for row in records)} domains")


if __name__ == "__main__":
    main()
