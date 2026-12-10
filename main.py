"""Standardize the `Type` tag on FOIA Coach source documents in DocumentCloud."""

import collections
import csv

from documentcloud.addon import AddOn
from documentcloud.constants import BULK_LIMIT
from documentcloud.exceptions import DoesNotExistError

from tags import (
    TYPE_KEY,
    DocType,
    as_email_policy,
    drop_type,
    has_no_pages,
    resolve,
)

REPORT = "tag-report.csv"


class TagManager(AddOn):
    def main(self):
        self.client.session.headers.update(
            {"User-Agent": "FOIA Coach Tag Manager (MuckRock DocumentCloud Add-On)"}
        )
        apply = self.data.get("apply", False)
        default = self.data.get("untagged_type")
        default = DocType(default) if default else None
        find_email = self.data.get("find_email_policies", False)

        self.set_message("Checking tags…")
        counts = collections.Counter()
        changed = 0
        pending = []
        with open(REPORT, "w+", newline="") as report:
            writer = csv.writer(report)
            writer.writerow(
                ["id", "title", "url", "status", "current Type", "new Type", "note"]
            )
            for doc in self.get_documents():
                if has_no_pages(doc.status, doc.page_count):
                    result = drop_type(doc.data)
                else:
                    result = resolve(doc.data, default)
                if find_email and result.new == DocType.SCHEDULE:
                    result = as_email_policy(result, page_text(doc))
                counts[result.status] += 1
                changed += result.changes
                if result.changes and apply:
                    pending.append(with_type(doc, result.new))
                    if len(pending) == BULK_LIMIT:
                        self.update_documents(pending)
                        pending = []
                writer.writerow(
                    [
                        doc.id,
                        doc.title,
                        doc.canonical_url,
                        result.status,
                        "; ".join(result.current),
                        result.new or "",
                        result.reason,
                    ]
                )
            if pending:
                self.update_documents(pending)
            self.upload_file(report)

        summary = ", ".join(f"{n} {status}" for status, n in sorted(counts.items()))
        verb = "Updated" if apply else "Would update"
        self.set_message(f"{verb} {changed} documents ({summary}). See {REPORT}.")

    def update_documents(self, updates):
        """Write up to `BULK_LIMIT` documents' data in one request."""
        self.client.patch("documents/", json=updates)


def with_type(doc, value):
    """A bulk-update entry giving `doc` a new `Type`, or none if `value` is None, keeping its other keys.

    The API replaces a document's whole `data` on update, so any edit made to
    the document after it was fetched is overwritten.
    """
    data = {k: v for k, v in doc.data.items() if k != TYPE_KEY}
    if value is not None:
        data[TYPE_KEY] = [value]
    return {"id": doc.id, "data": data}


def page_text(doc):
    """All of a document's page text, joined as the services importers join it; None if it has none."""
    try:
        pages = doc.get_json_text().get("pages", [])
    except DoesNotExistError:
        return None
    return "\n".join(p["contents"] for p in pages)


if __name__ == "__main__":
    TagManager().main()
