"""Spreadsheet-safe exports for both dashboard surfaces."""

import csv
import io

EXPORT_FIELDS = (
    "title", "company", "location", "url", "source", "status", "notes", "applied_at",
    "status_updated_at", "description",
)


def export_csv(records):
    def safe_cell(value):
        text = str(value or "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows({key: safe_cell(row.get(key)) for key in EXPORT_FIELDS} for row in records)
    return output.getvalue()
