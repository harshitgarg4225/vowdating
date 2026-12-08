"""Rebuild the list of Indian towns and cities the map and the city boxes use.

    pip install geonamescache
    python scripts/build_cities.py

Writes app/data/india_cities.json: [[name, lat, lng], ...], biggest first. app/geo.py reads it to place pins and
to suggest names as someone types.

The places come from GeoNames (geonames.org, CC BY 4.0) through the geonamescache package: every Indian place with
more than 15,000 people. Names are written without accents, the way people type them. Coordinates are kept to two
decimals (about a kilometre), which is all a pin ever shows.
"""
import json
import os
import unicodedata

import geonamescache

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def plain(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).strip()


def main():
    places = [c for c in geonamescache.GeonamesCache().get_cities().values() if c["countrycode"] == "IN"]
    places.sort(key=lambda c: -c["population"])
    seen, rows = set(), []
    for c in places:
        name = plain(c["name"])
        if not name.isascii() or len(name) < 3 or name.lower() in seen:      # the bigger place keeps a shared name
            continue
        seen.add(name.lower())
        rows.append([name, round(float(c["latitude"]), 2), round(float(c["longitude"]), 2)])
    with open(os.path.join(HERE, "app", "data", "india_cities.json"), "w") as fh:
        json.dump(rows, fh, separators=(",", ":"))
    print(len(rows), "places written")


if __name__ == "__main__":
    main()
