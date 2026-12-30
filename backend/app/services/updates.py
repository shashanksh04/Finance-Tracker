"""Applying a partial update to a record."""
from typing import Any


def apply_changes(record: Any, changes: dict[str, Any]) -> None:
    """Set the given fields, treating null as "clear" only where that is allowed.

    Update schemas make every field optional, so a client can send null for a
    field the record cannot be without. That leaves the field as it was.
    """
    columns = record.__table__.columns
    for field, value in changes.items():
        if value is not None or columns[field].nullable:
            setattr(record, field, value)
