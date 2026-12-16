"""Reads people from a CSV, keeping each person's name and email together."""

import csv
import io
import re

from pydantic import BaseModel

EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
NAME_HEADERS = {"name", "full name", "student name", "participant name"}


class Person(BaseModel):
    name: str
    email: str = ""


def valid_email(email: str) -> bool:
    return EMAIL.fullmatch(email) is not None


def read_rows(csv_text: str) -> list[list[str]]:
    """Return the CSV's rows, including the header, with spaces tidied up."""
    return [[" ".join(cell.split()) for cell in row] for row in csv.reader(io.StringIO(csv_text))]


def find_email_column(rows: list[list[str]]) -> int | None:
    """The first column with "email" in its header, or else the first one holding an email."""
    header = rows[0] if rows else []
    for column, title in enumerate(header):
        if "email" in title.lower().replace("-", "") and "@" not in title:
            return column
    columns = [column for row in rows for column, cell in enumerate(row) if valid_email(cell)]
    return min(columns, default=None)


def without_emails(rows: list[list[str]]) -> list[list[str]]:
    """The same rows with every email blanked out, so they can be sent to the AI."""
    email_column = find_email_column(rows)
    return [
        ["" if column == email_column or "@" in cell else cell for column, cell in enumerate(row)]
        for row in rows
    ]


def plain_names(rows: list[list[str]]) -> dict[int, str]:
    """Read names without AI, as {row number: name}: the "Name" column, or else the first one."""
    if not rows:
        return {}
    email_column = find_email_column(rows)
    titles = [title.lower() for title in rows[0]]
    name_column = next((i for i, title in enumerate(titles) if title in NAME_HEADERS), None)
    if name_column is None:
        name_column = 1 if email_column == 0 else 0
    return {
        number: row[name_column]
        for number, row in enumerate(rows)
        if number > 0 and len(row) > name_column and row[name_column]
    }


def match_emails(rows: list[list[str]], names: dict[int, str]) -> list[Person]:
    """Give each name the email from its own row."""
    column = find_email_column(rows)
    return [
        Person(name=names[number], email=row[column] if column is not None and len(row) > column else "")
        for number, row in enumerate(rows)
        if number in names
    ]
