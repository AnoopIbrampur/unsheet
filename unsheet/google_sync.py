"""Read one selected Google file and atomically publish to a local schedule."""

import argparse
import csv
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import quote
import uuid

from . import inbox, intake
from .store import Store


def _fetch(host, path):
    token = os.environ.get("UNSHEET_GOOGLE_ACCESS_TOKEN", "")
    if not re.fullmatch(r"[a-zA-Z0-9._~+/-]+=*", token):
        raise ValueError("Provide an existing OAuth access token via UNSHEET_GOOGLE_ACCESS_TOKEN.")
    # HTTPSConnection does not follow redirects. Never forward the bearer to another host.
    conn = http.client.HTTPSConnection(host, timeout=30)
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {token}"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Google returned HTTP {response.status}. Check access, source and quota.")
        expected_length = response.length
        data = response.read(intake.MAX_UPLOAD + 1)
        if len(data) > intake.MAX_UPLOAD:
            raise ValueError("Google response exceeds the 20 MB limit.")
        if expected_length is not None and expected_length != len(data):
            raise ValueError("Google returned an incomplete response.")
        return data
    except (OSError, http.client.HTTPException):
        raise ValueError("Cannot complete the Google request. Check connectivity and retry.") from None
    finally:
        conn.close()


def _sheet_csv(data):
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("Invalid Sheets response.") from None
    rows = obj.get("values") if isinstance(obj, dict) else None
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list):
        raise ValueError("The selected Google sheet has no header row.")
    width = len(rows[0])
    if (not 1 <= width <= intake.MAX_COLUMNS or len(rows)-1 > intake.MAX_ROWS
            or width * (len(rows)-1) > intake.MAX_CELLS):
        raise ValueError("The selected sheet exceeds Unsheet limits or lacks headers.")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    for row in rows:
        if not isinstance(row, list) or len(row) > width or not all(
                type(cell) in (str, int, float, bool) for cell in row):
            raise ValueError("Check the Google sheet headers and cell values.")
        # Sheets omits trailing empty cells.
        writer.writerow(row + [""] * (width - len(row)))
    return stream.getvalue().encode("utf-8")


def _source(file_id, kind, sheet):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", file_id):
        raise ValueError("Supply a Google file ID, not a URL.")
    if kind == "sheets":
        if not sheet or not sheet.strip() or not sheet.isprintable() or len(sheet) > 100:
            raise ValueError("Select the exact tab name with --sheet.")
        tab = quote("'" + sheet.replace("'", "''") + "'", safe="")
        return ("sheets.googleapis.com", f"/v4/spreadsheets/{file_id}/values/{tab}"
                "?majorDimension=ROWS&valueRenderOption=UNFORMATTED_VALUE&dateTimeRenderOption=FORMATTED_STRING")
    if kind not in ("csv", "xlsx") or sheet is not None:
        raise ValueError("Use --sheet only with --format sheets.")
    return "www.googleapis.com", f"/drive/v3/files/{file_id}?alt=media&supportsAllDrives=true"


def _config(store, key):
    with store.connect() as db:
        row = db.execute("SELECT config FROM schedules WHERE id=?", (key,)).fetchone()
    config = json.loads(row["config"]) if row else {}
    if "watch_role" not in config:
        raise ValueError("Choose an existing schedule configured to watch a folder.")
    return config


def _publish(folder, name, data):
    try:
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Refusing to replace a link or special file.")
        if inbox._read(folder, name, info) == data:
            return False
    temp = ".sync-" + uuid.uuid4().hex
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
    try:
        with os.fdopen(fd, "wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temp, name, src_dir_fd=folder, dst_dir_fd=folder)
    except BaseException:
        os.unlink(temp, dir_fd=folder)
        raise
    return True


def sync(store, key, file_id, kind, sheet=None):
    host, path = _source(file_id, kind, sheet)
    config = _config(store, key)
    with inbox._folder(store, key) as folder:
        data = _fetch(host, path)
        if kind == "sheets":
            data = _sheet_csv(data)
        suffix = "xlsx" if kind == "xlsx" else "csv"
        name = f"google-{hashlib.sha256(path.encode()).hexdigest()[:16]}.{suffix}"
        table = intake.parse(data, name, config.get("watch_sheet") if kind == "xlsx" else None)
        if not table["rows"]:
            raise ValueError("The selected file has no data rows.")
        role = config["watch_role"]
        inbox.FreshInput(store, role, table).tables({role: config["inputs"][role]})
        _config(store, key)  # Do not publish if the schedule was removed during the request.
        return _publish(folder, name, data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data-dir", type=Path, default=os.environ.get("UNSHEET_DATA_DIR", ".unsheet"))
    cli.add_argument("--schedule", required=True, help="Inbox schedule ID")
    cli.add_argument("--file-id", required=True, help="Drive or Google Sheets file ID")
    cli.add_argument("--format", required=True, choices=("csv", "xlsx", "sheets"))
    cli.add_argument("--sheet", help="Exact tab name for Google Sheets")
    args = cli.parse_args()
    if not (args.data_dir / "unsheet.sqlite3").is_file():
        cli.error("Select an existing workspace with --data-dir.")
    try:
        changed = sync(Store(args.data_dir), args.schedule, args.file_id, args.format, args.sheet)
    except (ValueError, KeyError) as exc:
        cli.error(str(exc))
    print("Published to the schedule inbox." if changed else "Source unchanged.")


if __name__ == "__main__":
    main()
