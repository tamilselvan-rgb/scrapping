from __future__ import annotations

import csv
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests

API = "https://exhibitors.ces.tech/8_0/ajax/remote-proxy.cfm"
BASE = "https://exhibitors.ces.tech/8_0"
GALLERY = "https://exhibitors.ces.tech/8_0/explore/exhibitor-gallery.cfm?featured=false"
OUT = Path(__file__).parent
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


def fetch_exhibitors(session: requests.Session) -> list[dict]:
    params = {
        "action": "search",
        "searchtype": "exhibitorgallery",
        "searchsize": "5000",
        "start": "0",
    }
    response = session.get(API, params=params, timeout=180)
    response.raise_for_status()
    data = response.json()
    if not data.get("SUCCESS"):
        raise RuntimeError(data.get("ERRORMESSAGE", "CES search API failed"))
    hits = data["DATA"]["results"]["exhibitor"]["hit"]
    print(f"API returned {len(hits)} of {int(data['DATA']['totalhits'])} exhibitors")
    return hits


def js_string(source: str, key: str) -> str:
    match = re.search(rf"{key}:\s*\"((?:\\.|[^\"\\])*)\"", source)
    if not match:
        return ""
    try:
        return json.loads(f'"{match.group(1)}"')
    except json.JSONDecodeError:
        return match.group(1)


def parse_profile(exhibitor: dict) -> dict:
    fields = exhibitor["fields"]
    exhid = fields["exhid_l"]
    profile_url = f"{BASE}/exhibitor/exhibitor-details.cfm?exhid={exhid}"
    try:
        response = requests.get(
            profile_url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; exhibitor research)",
                "Referer": GALLERY,
            },
            timeout=60,
        )
        response.raise_for_status()
        source = response.text
    except requests.RequestException as exc:
        print(f"Profile failed for {fields.get('exhname_t', exhid)}: {exc}")
        source = ""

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
    booth = ", ".join(str(value).replace("randomstring", "") for value in booths)
    return {
        "exhibitor_name": fields.get("exhname_t", ""),
        "domain": root_domain(js_string(source, "websiteValue")),
        "contact_number": js_string(source, "phoneValue"),
        "mail": "",
        "location": location,
        "country": str(address.get("COUNTRY", "")).strip(),
        "booth": booth,
        "hall": ", ".join(str(value) for value in fields.get("hallid_la", [])),
        "description": html.unescape(fields.get("exhdesc_t", "")).strip(),
        "profile_url": profile_url,
    }


def main() -> None:
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (compatible; exhibitor research)",
        "Referer": GALLERY,
        "X-Requested-With": "XMLHttpRequest",
    })
    exhibitors = fetch_exhibitors(session)
    records = []
    with ThreadPoolExecutor(max_workers=24) as executor:
        jobs = [executor.submit(parse_profile, exhibitor) for exhibitor in exhibitors]
        for index, job in enumerate(as_completed(jobs), 1):
            records.append(job.result())
            if index % 250 == 0:
                print(f"Visited {index}/{len(jobs)} profiles")
    records.sort(key=lambda row: row["exhibitor_name"].casefold())
    with (OUT / "CES_2027_exhibitors.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    (OUT / "CES_2027_exhibitors.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Exported {len(records)} exhibitors; "
          f"{sum(bool(row['domain']) for row in records)} domains; "
          f"{sum(bool(row['booth']) for row in records)} booths")


if __name__ == "__main__":
    main()
