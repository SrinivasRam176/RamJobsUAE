"""Separate employers to investigate from verified feeds enabled for discovery."""

import json
from pathlib import Path

REGISTRY_PATH = Path(__file__).with_name("data") / "employers.json"


def employers():
    with REGISTRY_PATH.open(encoding="utf-8") as registry:
        return json.load(registry)


def verified_sources():
    return {
        f"{row['employer']} · {row['provider']}": (row["provider"], row["board"], row["employer"])
        for row in employers() if row["state"] == "validated"
    }


def sector_sources(sector):
    return {
        f"{row['employer']} · {row['provider']}": (row["provider"], row["board"], row["employer"])
        for row in employers() if row["state"] == "validated" and row["sector"] == sector
    }
