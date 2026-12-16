"""Remembers every certificate's ID in MySQL, so the verify page can check it is genuine."""

import os
from datetime import date
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

# Read the MYSQL_... settings from the .env file in the project folder.
load_dotenv(Path(__file__).parent.parent / ".env")

DatabaseError = mysql.connector.Error  # what MySQL raises if it is down or the password is wrong


def connect():
    """Connect to MySQL, creating the database and table the first time."""
    connection = mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
    )
    database = os.getenv("MYSQL_DATABASE", "certify")
    cursor = connection.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{database}`")
    connection.database = database
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS certificates ("
        " id CHAR(8) PRIMARY KEY, name VARCHAR(255) NOT NULL, issued DATE NOT NULL)"
    )
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS emails ("
        " certificate_id CHAR(8) PRIMARY KEY, email VARCHAR(320) NOT NULL,"
        " status VARCHAR(10) NOT NULL, updated DATETIME NOT NULL)"
    )
    return connection


def save_certificates(certificates: list[tuple[str, str]]) -> None:
    """Save (ID, name) pairs, all issued today."""
    connection = connect()
    rows = [(certificate_id, name, date.today()) for certificate_id, name in certificates]
    connection.cursor().executemany("INSERT INTO certificates (id, name, issued) VALUES (%s, %s, %s)", rows)
    connection.commit()
    connection.close()


def save_email(certificate_id: str, email: str, status: str) -> None:
    """Record whether the certificate's email was "sent" or "failed"."""
    connection = connect()
    connection.cursor().execute(
        "REPLACE INTO emails (certificate_id, email, status, updated) VALUES (%s, %s, %s, NOW())",
        (certificate_id, email, status),
    )
    connection.commit()
    connection.close()


def find_certificate(certificate_id: str) -> tuple[str, date] | None:
    """Return (name, issue date) for the ID, or None if no such certificate was made."""
    connection = connect()
    cursor = connection.cursor()
    cursor.execute("SELECT name, issued FROM certificates WHERE id = %s", (certificate_id,))
    found = cursor.fetchone()
    connection.close()
    return found
