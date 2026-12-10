"""Shared discovery presets and a bounded, public-only snapshot command."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from employer_registry import verified_sources
from engine import discover, is_uae
from tracker import canonical_url

SOURCES = {
    "Careem · Greenhouse": ("Greenhouse", "careem", "Careem"),
    "Binance · Lever": ("Lever", "binance", "Binance"),
    "Accor · SmartRecruiters": ("SmartRecruiters", "AccorHotel", "Accor"),
}


def collect(sources, uae_only=True):
    records, reports = {}, []
    for provider, board, company in sources:
        try:
            listings = discover(provider, board, company)
            selected = [job for job in listings if not uae_only or is_uae(job["location"])]
            if provider == "Workable":
                selected = selected[:100]
            valid = []
            for job in selected:
                try:
                    valid.append((canonical_url(job["url"]), job))
                except ValueError:
                    continue
            for key, job in valid:
                records[key] = job
            reports.append(dict(company=company, provider=provider, fetched=len(listings),
                                selected=len(valid), invalid_urls=len(selected) - len(valid)))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            code = getattr(error, "code", None)
            reports.append(dict(company=company, provider=provider,
                                error=f"HTTP {code}" if code else type(error).__name__))
    return list(records.values()), reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--board", action="append", choices=list(verified_sources()),
                        help="Select up to three feeds instead of checking every verified feed.")
    args = parser.parse_args()
    if args.board and len(args.board) > 3:
        parser.error("Select at most three verified feeds per run.")
    verified = verified_sources()
    selected = [verified[name] for name in dict.fromkeys(args.board)] if args.board else verified.values()
    listings, sources = collect(selected)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sources": sources,
        "jobs": listings,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for result in sources:
        print(json.dumps(result))
    print(f"{len(listings)} unique UAE listings")
    return 1 if all("error" in result for result in sources) else 0


if __name__ == "__main__":
    raise SystemExit(main())
