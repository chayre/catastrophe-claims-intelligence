"""Download the official NWS public-zone to county correlation file."""

from __future__ import annotations

import urllib.request
from pathlib import Path


SOURCE_URL = "https://www.weather.gov/source/gis/Shapefiles/County/bp16ap26.dbx"
OUTPUT = Path("data/raw/nws/bp16ap26_zone_county.dbx")


def main() -> None:
    request = urllib.request.Request(
        SOURCE_URL,
        headers={"User-Agent": "catastrophe-claims-intelligence/0.1"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        content = response.read()

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(content)
    print(f"Wrote {len(content):,} bytes to {OUTPUT}")


if __name__ == "__main__":
    main()

