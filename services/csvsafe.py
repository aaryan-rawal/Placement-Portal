"""CSV output that a spreadsheet will not execute as a formula."""

import csv, io

triggers = ("=", "+", "-", "@", "＝", "＋", "－", "＠")


def safe(value):
    text = "" if value is None else str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(triggers):
        return "'" + text
    return text


def build(header, rows):
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe(v) for v in row])
    return ("\ufeff" + out.getvalue()).encode("utf-8")
