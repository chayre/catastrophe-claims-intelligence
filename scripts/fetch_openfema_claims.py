"""Download the complete OpenFEMA NFIP claims extract for an event window."""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path


API_URL = "https://www.fema.gov/api/open/v3/NfipClaims"
PAGE_SIZE = 1_000


def build_url(state: str, start_date: str, end_date: str, top: int, skip: int) -> str:
    filter_expression = (
        f"state eq '{state}' and "
        f"dateOfLoss ge '{start_date}T00:00:00.000Z' and "
        f"dateOfLoss le '{end_date}T23:59:59.999Z'"
    )
    query = urllib.parse.urlencode(
        {
            "$filter": filter_expression,
            "$top": top,
            "$skip": skip,
            "$orderby": "id asc",
        }
    )
    return f"{API_URL}?{query}"


def request_json(url: str, retries: int = 5) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "catastrophe-claims-intelligence/0.1"},
    )
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except Exception:
            if attempt == retries - 1:
                raise
            delay = 2**attempt
            print(f"Request failed; retrying in {delay} second(s)", flush=True)
            time.sleep(delay)
    raise RuntimeError("Unreachable retry state")


def download(
    output: Path,
    state: str,
    start_date: str,
    end_date: str,
    max_records: int | None = None,
) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    partial_output = output.with_suffix(f"{output.suffix}.part")
    written = 0

    try:
        with partial_output.open("w", encoding="utf-8", newline="\n") as handle:
            while max_records is None or written < max_records:
                top = PAGE_SIZE
                if max_records is not None:
                    top = min(top, max_records - written)
                url = build_url(state, start_date, end_date, top=top, skip=written)
                rows = request_json(url).get("NfipClaims", [])
                if not rows:
                    break

                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
                    handle.write("\n")
                written += len(rows)
                print(f"Downloaded {written:,} FEMA claims", flush=True)

                if len(rows) < top:
                    break

        partial_output.replace(output)
    except Exception:
        print(f"Download stopped; incomplete data remain at {partial_output}")
        raise
    return written


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", default="TX")
    parser.add_argument("--start-date", default="2017-08-25")
    parser.add_argument("--end-date", default="2017-09-10")
    parser.add_argument(
        "--max-records",
        type=int,
        help="Optional diagnostic cap; omit to download every matching record.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/raw/openfema/nfip_claims_tx_harvey_2017.jsonl"),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    count = download(
        output=args.output,
        state=args.state,
        start_date=args.start_date,
        end_date=args.end_date,
        max_records=args.max_records,
    )
    print(f"Wrote {count:,} records to {args.output}")


if __name__ == "__main__":
    main()
