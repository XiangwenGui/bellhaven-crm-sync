"""Scrape every Bellhaven community from the website into data/locations.json."""
import json
import os
import re

import requests
from bs4 import BeautifulSoup

SITE = "https://analyst-assessment-production.up.railway.app"


def get_page(path):
    response = requests.get(SITE + path, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def find_community_links():
    """Return the unique /communities/<slug> paths from the home page and directory."""
    # The home page matters: a new community can be announced there
    # before it is added to the directory.
    links = set()
    next_path = "/communities?page=1"
    pages = [get_page("/")]
    while next_path:
        page = get_page(next_path)
        pages.append(page)
        number = int(next_path.split("=")[1]) + 1
        next_path = f"/communities?page={number}"
        if not page.find("a", href=next_path):
            next_path = None

    for page in pages:
        for a in page.find_all("a", href=re.compile(r"^/communities/[^/?]+$")):
            links.add(a["href"])
    return sorted(links)


def scrape_community(path):
    page = get_page(path)

    # The page is a list of <dt>label</dt><dd>value</dd> pairs.
    details = {dt.text.strip(): dt.find_next_sibling("dd") for dt in page.find_all("dt")}

    # Address looks like "1800 N Blanchard St<br>Findlay, OH 45840".
    street, city_line = details["Address"].get_text("\n").strip().split("\n")
    city, state, zip_code = re.match(r"(.+), ([A-Z]{2}) (\d{5})", city_line).groups()

    return {
        "name": page.h1.text.strip(),
        "address": street.strip(),
        "city": city,
        "state": state,
        "zip": zip_code,
        "phone": details["Phone"].text.strip(),
        "care_offerings": [b.text.strip() for b in details["Care Offerings"].find_all(class_="badge")],
        "url": SITE + path,
    }


def main():
    locations = [scrape_community(path) for path in find_community_links()]
    os.makedirs("data", exist_ok=True)
    with open("data/locations.json", "w") as f:
        json.dump(locations, f, indent=2)
    print(f"Saved {len(locations)} locations")


if __name__ == "__main__":
    main()
