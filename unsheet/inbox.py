"""Read one changed spreadsheet from a schedule's private local inbox."""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
import time

from . import intake


def directory(store, key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Invalid schedule ID.")
    return store.path.absolute().parent / "inbox" / key


@contextmanager
def _folder(store, key, create=False):
    if os.environ.get("UNSHEET_DISABLE_INBOX") == "1":
        raise ValueError("Local inboxes are disabled on this server.")
    path = directory(store, key)
    if not (hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd and os.scandir in os.supports_fd):
        raise ValueError("Local inboxes require safe directory access on macOS or Linux.")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        if create:
            path.parent.mkdir(mode=0o700, exist_ok=True)
        parent = os.open(path.parent, flags)
        try:
            if create:
                os.mkdir(key, mode=0o700, dir_fd=parent)
            folder = os.open(key, flags, dir_fd=parent)
            try:
                yield folder
            finally:
                os.close(folder)
        finally:
            os.close(parent)
    except OSError as exc:
        raise ValueError("Cannot access this inbox. Check its folder, permissions and files.") from exc


def provision(store, key):
    with _folder(store, key, create=True):
        return str(directory(store, key))


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def _newest(folder):
    winner = None
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith((".", "~$")) or Path(entry.name).suffix.lower() not in (".csv", ".xlsx"):
                continue
            info = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                continue
            if winner is None or (info.st_mtime_ns, entry.name) > (winner[1].st_mtime_ns, winner[0]):
                winner = entry.name, info
    return winner


def _read(folder, name, info):
    if info.st_size > intake.MAX_UPLOAD:
        raise ValueError("The newest inbox file exceeds the 20 MB limit.")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    with os.fdopen(fd, "rb") as source:
        if _stamp(info) != _stamp(os.fstat(fd)):
            return None
        data = source.read(intake.MAX_UPLOAD + 1)
        if len(data) != info.st_size or _stamp(info) != _stamp(os.fstat(fd)):
            return None
        return data


def _schema(table):
    return {c["name"]: c["type"] for c in intake.profile(table, 0)["columns"]}


class FreshInput:
    """Substitute one checked input for evaluation without mutating saved uploads."""

    def __init__(self, store, role, table):
        self.store, self.role, self.table = store, role, table

    def tables(self, bindings):
        tables = self.store.tables(bindings)
        before, after = _schema(tables[self.role]), _schema(self.table)
        if before.keys() != after.keys():
            missing = ", ".join(sorted(before.keys() - after.keys())) or "none"
            extra = ", ".join(sorted(after.keys() - before.keys())) or "none"
            raise ValueError(f"Inbox columns changed. Missing: {missing[:200]}. Unexpected: {extra[:200]}.")
        for column, kind in before.items():
            current = after[column]
            if kind == current or kind in ("unknown", "mixed") or {kind, current} <= {"integer", "number"}:
                continue
            raise ValueError(f"Inbox column {column!r} changed from {kind} to {current}. Check the new file.")
        tables[self.role] = self.table
        return tables


def refresh(store, key, config, automatic):
    """Return an evaluation source or a reason to defer. Only checkpoint after success."""
    with _folder(store, key) as folder:
        newest = _newest(folder)
        if newest is None:
            return None, "Waiting for a CSV or XLSX file."
        name, info = newest
        if not name.isprintable():
            raise ValueError("Rename the inbox file using printable characters.")
        if automatic and info.st_mtime_ns < config.get("watch_mtime_ns", 0):
            return None, "Waiting for a newer export."
        if automatic and time.time_ns() - info.st_mtime_ns < 5_000_000_000:
            return None, "File just changed. Checking again on the next interval."
        data = _read(folder, name, info)
    if data is None:
        return None, "File changed during reading. Try again once the export finishes."
    digest = hashlib.sha256(data).hexdigest()
    if automatic and digest == config.get("watch_digest"):
        # Removing a duplicate later must not cause a rollback to an older export.
        config["watch_mtime_ns"] = info.st_mtime_ns
        return None, "No change since the last run."
    role = config["watch_role"]
    sheet = config.get("watch_sheet") if name.lower().endswith(".xlsx") else None
    table = intake.parse(data, name, sheet)
    if not table["rows"]:
        raise ValueError("The inbox export has headers but no data rows.")
    config.update(watch_digest=digest, watch_mtime_ns=info.st_mtime_ns, watch_file=name)
    return FreshInput(store, role, table), f"Read {name}."
