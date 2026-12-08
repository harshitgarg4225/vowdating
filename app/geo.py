"""City centres for map pins, plus the rounding that keeps pins anonymous.

Two sources. CITIES is set by hand: the places we care most about, with the spellings people use. PLACES is every
Indian town and city of more than 15,000 people, from GeoNames (CC BY 4.0), rebuilt with scripts/build_cities.py.
A hand-set place wins over the list.
"""
import hashlib
import json
import os

CITIES = {
    "delhi": (28.61, 77.21), "new delhi": (28.61, 77.21), "gurugram": (28.46, 77.03), "gurgaon": (28.46, 77.03),
    "noida": (28.54, 77.39), "faridabad": (28.41, 77.31), "ghaziabad": (28.67, 77.45), "mumbai": (19.08, 72.88),
    "navi mumbai": (19.03, 73.03), "thane": (19.22, 72.98), "pune": (18.52, 73.86), "bengaluru": (12.97, 77.59),
    "bangalore": (12.97, 77.59), "hyderabad": (17.39, 78.49), "chennai": (13.08, 80.27), "kolkata": (22.57, 88.36),
    "ahmedabad": (23.02, 72.57), "surat": (21.17, 72.83), "vadodara": (22.31, 73.18), "rajkot": (22.30, 70.80),
    "jaipur": (26.91, 75.79), "udaipur": (24.59, 73.71), "jodhpur": (26.24, 73.02), "chandigarh": (30.73, 76.78),
    "mohali": (30.70, 76.72), "panchkula": (30.69, 76.86), "patiala": (30.34, 76.39), "nabha": (30.37, 76.15),
    "ludhiana": (30.90, 75.85), "amritsar": (31.63, 74.87), "jalandhar": (31.33, 75.58), "bathinda": (30.21, 74.95),
    "lucknow": (26.85, 80.95), "kanpur": (26.45, 80.33), "agra": (27.18, 78.01), "varanasi": (25.32, 82.97),
    "meerut": (28.98, 77.71), "dehradun": (30.32, 78.03), "shimla": (31.10, 77.17), "jammu": (32.73, 74.86),
    "srinagar": (34.08, 74.80), "indore": (22.72, 75.86), "bhopal": (23.26, 77.41), "nagpur": (21.15, 79.09),
    "nashik": (20.00, 73.79), "raipur": (21.25, 81.63), "patna": (25.59, 85.14), "ranchi": (23.34, 85.31),
    "bhubaneswar": (20.30, 85.82), "guwahati": (26.14, 91.74), "kochi": (9.93, 76.27),
    "thiruvananthapuram": (8.52, 76.94), "coimbatore": (11.02, 76.96), "mysuru": (12.30, 76.64),
    "mangaluru": (12.91, 74.86), "visakhapatnam": (17.69, 83.22), "goa": (15.49, 73.83), "panaji": (15.49, 73.83),
    "zirakpur": (30.64, 76.82), "yamunanagar": (30.13, 77.27), "vasai": (19.39, 72.84),
}
# other names people type for a place on the list
ALIASES = {"bombay": "mumbai", "calcutta": "kolkata", "madras": "chennai", "allahabad": "prayagraj", "mysore": "mysuru",
           "mangalore": "mangaluru", "trivandrum": "thiruvananthapuram", "cochin": "kochi", "pondicherry": "puducherry",
           "vizag": "visakhapatnam", "baroda": "vadodara", "banaras": "varanasi", "benares": "varanasi", "kashi": "varanasi",
           "kapurthala": "kapurthala town", "malerkotla": "maler kotla", "rupnagar": "ropar", "kurukshetra": "thanesar",
           "darjeeling": "darjiling", "dombivli": "dombivali", "trichy": "tiruchirappalli", "ncr": "delhi"}


def _load() -> list:
    try:
        with open(os.path.join(os.path.dirname(__file__), "data", "india_cities.json")) as fh:
            return [(str(name), float(lat), float(lng)) for name, lat, lng in json.load(fh)]
    except (OSError, ValueError):
        return []                # without the file the hand-set places still work


PLACES = _load()                                                    # [(name, lat, lng)], biggest first
SPOT = {name.lower(): (lat, lng) for name, lat, lng in PLACES}      # every name we can place
SPOT.update(CITIES)
SHOWN = {name.lower(): name for name, _, _ in PLACES}               # how a name is written; hand-set ones are title-cased

# rough box around India, so a stray click in the ocean is ignored
LAT_RANGE, LNG_RANGE = (6.0, 37.5), (68.0, 97.5)


def in_india(lat, lng):
    return LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LNG_RANGE[0] <= lng <= LNG_RANGE[1]


def lookup(city: str):
    """First part of 'Patiala, Punjab' -> (lat, lng), or None when we do not know the city."""
    key = " ".join((city or "").split(",")[0].lower().split())
    return SPOT.get(ALIASES.get(key, key))


def approx(lat: float, lng: float, salt: str = ""):
    """Round to about 1 km and nudge by a fixed, salt-dependent amount, so the pin
    is never the person's real spot and two people in one city do not stack."""
    h = hashlib.sha256(salt.encode()).digest()
    dx = (h[0] / 255 - 0.5) * 0.03
    dy = (h[1] / 255 - 0.5) * 0.03
    return round(lat + dy, 2), round(lng + dx, 2)


def pin_for(city: str, lat=None, lng=None, salt: str = ""):
    """Pick the pin for a new profile: their own map click if they made one, else the city centre."""
    if lat is not None and lng is not None and in_india(lat, lng):
        return approx(lat, lng, salt)
    c = lookup(city)
    return approx(c[0], c[1], salt) if c else (None, None)


def km(lat1, lng1, lat2, lng2) -> float:
    """Distance between two points on the map, in kilometres."""
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def written(key: str) -> str:
    return SHOWN.get(key) or key.title()


def nearest(lat, lng) -> str:
    """Name of the closest place we know, to describe a point in words."""
    near = [k for k, (a, b) in SPOT.items() if abs(a - lat) < 1.5 and abs(b - lng) < 1.5] or list(CITIES)
    return written(min(near, key=lambda k: km(lat, lng, *SPOT[k])))


def names() -> list:
    """Every place name, for suggestions as someone types: the ones set by hand, then the rest, biggest first."""
    out, seen = [], set()
    for key in list(CITIES) + [name.lower() for name, _, _ in PLACES]:
        if key not in seen:
            seen.add(key)
            out.append(written(key))
    return out


def city_points(limit: int = 260) -> list:
    """[[name, lat, lng]], one name per place, for the region picker: the hand-set places and the biggest of the rest."""
    seen, out = set(), []
    for key in list(CITIES) + [name.lower() for name, _, _ in PLACES[:limit]]:
        spot = SPOT[key]
        if spot not in seen:
            seen.add(spot)
            out.append([written(key), spot[0], spot[1]])
    return sorted(out)
