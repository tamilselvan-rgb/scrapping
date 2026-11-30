from __future__ import annotations

import csv
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests

OUT = Path(__file__).parent
API = "https://ppaiexpo27.mapyourshow.com/8_0/ajax/remote-proxy.cfm"
BASE = "https://ppaiexpo27.mapyourshow.com/8_0"
GALLERY = "https://ppaiexpo27.mapyourshow.com/8_0/explore/exhibitor-gallery.cfm?featured=false"
FIELDS = [
    "exhibitor_name", "domain", "contact_number", "mail", "location",
    "country", "booth", "hall", "description", "profile_url",
]
BAD_DOMAINS = {
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "youtube.com", "wikipedia.org",
}


def root_domain(value: str) -> str:
    value = html.unescape((value or "").strip())
    if not value:
        return ""
    if not value.startswith(("http://", "https://")):
        value = "https://" + value
    host = (urlparse(value).hostname or "").lower().removeprefix("www.")
    if not host or any(host == bad or host.endswith("." + bad) for bad in BAD_DOMAINS):
        return ""
    return host


def js_string(source: str, key: str) -> str:
    match = re.search(rf"{key}:\s*\"((?:\\.|[^\"\\])*)\"", source)
    if not match:
        return ""
    try:
        return json.loads(f'"{match.group(1)}"')
    except json.JSONDecodeError:
        return match.group(1)


def fetch_api() -> list[dict]:
    response = requests.get(
        API,
        params={
            "action": "search",
            "searchtype": "exhibitorgallery",
            "searchsize": "5000",
            "start": "0",
        },
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; exhibitor research)",
            "Referer": GALLERY,
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=180,
    )
    response.raise_for_status()
    data = response.json()
    if not data.get("SUCCESS"):
        raise RuntimeError(data.get("ERRORMESSAGE", "PPAI API failed"))
    hits = data["DATA"]["results"]["exhibitor"]["hit"]
    print(f"API returned {len(hits)} of {int(data['DATA']['totalhits'])} exhibitors")
    return hits


def scrape_profile(hit: dict) -> dict:
    fields = hit["fields"]
    exhid = fields["exhid_l"]
    profile_url = f"{BASE}/exhibitor/exhibitor-details.cfm?exhid={exhid}"
    source = ""
    for attempt in range(3):
        try:
            response = requests.get(
                profile_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; exhibitor research)",
                    "Referer": GALLERY,
                },
                timeout=45,
            )
            response.raise_for_status()
            source = response.text
            break
        except requests.RequestException as exc:
            if attempt == 2:
                print(f"Profile failed: {fields.get('exhname_t', exhid)} ({exc})")
            else:
                time.sleep(1 + attempt)

    address = {}
    address_match = re.search(
        r"addressValues:\s*(\{.*?\}),\s*websiteValue:", source, re.S
    )
    if address_match:
        try:
            address = json.loads(address_match.group(1))
        except json.JSONDecodeError:
            pass
    location = ", ".join(
        str(address.get(key, "")).strip()
        for key in ("ADDRESS1", "ADDRESS2", "ADDRESS3", "CITY", "STATE", "ZIP")
        if str(address.get(key, "")).strip()
    )
    booths = fields.get("boothsdisplay_la") or fields.get("booths_la") or []
    return {
        "exhibitor_name": fields.get("exhname_t", ""),
        "domain": root_domain(js_string(source, "websiteValue")),
        "contact_number": js_string(source, "phoneValue"),
        "mail": "",
        "location": location,
        "country": str(address.get("COUNTRY", "")).strip(),
        "booth": ", ".join(str(value).replace("randomstring", "") for value in booths),
        "hall": ", ".join(str(value) for value in fields.get("hallid_la", [])),
        "description": "",
        "profile_url": profile_url,
    }


def main() -> None:
    hits = fetch_api()
    records = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        jobs = [executor.submit(scrape_profile, hit) for hit in hits]
        for index, job in enumerate(as_completed(jobs), 1):
            records.append(job.result())
            if index % 100 == 0:
                print(f"Visited {index}/{len(jobs)} profiles")
    records.sort(key=lambda row: row["exhibitor_name"].casefold())
    with (OUT / "PPAI_EXPO_2027_exhibitors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    (OUT / "PPAI_EXPO_2027_exhibitors.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(records)} exhibitors; "
          f"{sum(bool(row['domain']) for row in records)} domains; "
          f"{sum(bool(row['booth']) for row in records)} booths")


if __name__ == "__main__":
    main()
