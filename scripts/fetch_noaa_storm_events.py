"""Download and filter NOAA Storm Events details for the Harvey window."""

from __future__ import annotations

import csv
import gzip
import io
import re
import urllib.parse
import urllib.request
from pathlib import Path


INDEX_URL = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
YEAR = 2017
OUTPUT = Path("data/raw/noaa/storm_events_tx_harvey_2017.csv")


def discover_latest_details_url(year: int) -> str:
    request = urllib.request.Request(
        INDEX_URL,
        headers={"User-Agent": "catastrophe-claims-intelligence/0.1"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        listing = response.read().decode("utf-8", errors="replace")

    pattern = rf"StormEvents_details-ftp_v1\.0_d{year}_c\d{{8}}\.csv\.gz"
    matches = sorted(set(re.findall(pattern, listing)))
    if not matches:
        raise RuntimeError(f"No NOAA details archive found for {year}")
    return urllib.parse.urljoin(INDEX_URL, matches[-1])


def event_in_window(row: dict[str, str]) -> bool:
    if row.get("STATE", "").upper() != "TEXAS":
        return False
    yearmonth = int(row.get("BEGIN_YEARMONTH") or 0)
    day = int(row.get("BEGIN_DAY") or 0)
    encoded = yearmonth * 100 + day
    return 20170825 <= encoded <= 20170910


def download_and_filter(url: str, output: Path) -> int:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "catastrophe-claims-intelligence/0.1"},
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    with urllib.request.urlopen(request, timeout=180) as response:
        compressed = response.read()

    text_stream = io.TextIOWrapper(
        gzip.GzipFile(fileobj=io.BytesIO(compressed)),
        encoding="utf-8",
        errors="replace",
        newline="",
    )
    reader = csv.DictReader(text_stream)
    rows = [row for row in reader if event_in_window(row)]

    if not reader.fieldnames:
        raise RuntimeError("NOAA archive did not contain a CSV header")

    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    url = discover_latest_details_url(YEAR)
    print(f"Using {url}")
    count = download_and_filter(url, OUTPUT)
    print(f"Wrote {count:,} NOAA events to {OUTPUT}")


if __name__ == "__main__":
    main()

