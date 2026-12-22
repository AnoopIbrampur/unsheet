"""Bounded local spreadsheet intake and safe CSV export."""

import csv
from datetime import date, datetime, timedelta
import io
import math
from pathlib import Path
import posixpath
import re
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

MAX_UPLOAD = 20 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 250
MAX_CELLS = 1_000_000
MAX_XML_PART = 16 * 1024 * 1024
MAX_CELL_LENGTH = 32_767

_INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)")
_NUMBER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_XLSX_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T.*)?")
_RELATION_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_STRICT_RELATION_ID = "{http://purl.oclc.org/ooxml/officeDocument/relationships}id"


class IntakeError(ValueError):
    """Invalid, unsupported, or oversized spreadsheet content."""


def _headers(values):
    names = [str(value).strip() if value is not None else "" for value in values]
    if not names or any(not name for name in names):
        raise IntakeError("Every column in the header row needs a name.")
    if max(map(len, names)) > 200:
        raise IntakeError("Column names may contain up to 200 characters.")
    if len(set(names)) != len(names):
        raise IntakeError("Column names must be unique.")
    if len(names) > MAX_COLUMNS:
        raise IntakeError(f"Tables may have up to {MAX_COLUMNS:,} columns.")
    return names


def _limits(row_count, column_count):
    if row_count > MAX_ROWS or column_count * row_count > MAX_CELLS:
        raise IntakeError(f"Tables may have up to {MAX_ROWS:,} rows and {MAX_CELLS:,} cells.")


def _csv_number(value):
    if _INTEGER.fullmatch(value) and len(value.lstrip("+-")) < 16:
        return int(value)
    if (
        _NUMBER.fullmatch(value)
        and len(re.match(r"[+-]?([0-9]+)", value).group(1)) < 16
    ):
        number = float(value)
        if math.isfinite(number):
            return number
    return value


def _infer_csv(rows, width):
    for index in range(width):
        values = [row[index] for row in rows]
        present = [value for value in values if value is not None]
        if not present:
            continue
        if all(value.casefold() in ("true", "false") for value in present):
            for row in rows:
                if row[index] is not None:
                    row[index] = row[index].casefold() == "true"
            continue
        parsed = [_csv_number(value) for value in present]
        if all(not isinstance(value, str) for value in parsed):
            numbers = iter(parsed)
            for row in rows:
                if row[index] is not None:
                    row[index] = next(numbers)


def _parse_csv(data):
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise IntakeError("Save the CSV as UTF-8 and upload it again.") from error
    if "\x00" in decoded:
        raise IntakeError("CSV files cannot contain NUL bytes.")
    reader = csv.reader(io.StringIO(decoded, newline=""), strict=True)
    rows = []
    try:
        columns = _headers(next(reader, []))
        for row in reader:
            if not row:
                continue
            if len(row) != len(columns):
                raise IntakeError(
                    f"CSV line {reader.line_num} has {len(row)} fields. "
                    f"The header has {len(columns)}."
                )
            if any(len(value) > MAX_CELL_LENGTH for value in row):
                raise IntakeError(f"CSV line {reader.line_num} contains an oversized cell.")
            _limits(len(rows) + 1, len(columns))
            rows.append([value if value.strip() else None for value in row])
    except csv.Error as error:
        raise IntakeError(f"Invalid CSV near line {reader.line_num}: {error}") from error
    _infer_csv(rows, len(columns))
    return {"columns": columns, "rows": rows}


def _xml(archive, name):
    try:
        member = archive.getinfo(name)
        if member.file_size > MAX_XML_PART:
            raise IntakeError(f"The XLSX part {name} is too large.")
        data = archive.read(member)
        decoded = data.decode("utf-8-sig")
        if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", decoded, re.IGNORECASE):
            raise IntakeError("XLSX files cannot contain XML document types or entities.")
        return ElementTree.fromstring(decoded)
    except (KeyError, ElementTree.ParseError, UnicodeDecodeError, RuntimeError) as error:
        raise IntakeError(f"The XLSX part {name} is missing or unreadable.") from error


def _check_archive(archive):
    members = archive.infolist()
    names = [member.filename for member in members]
    if len(names) > 1_000 or sum(member.file_size for member in members) > MAX_UPLOAD * 2:
        raise IntakeError("The XLSX expands beyond the workbook size limit.")
    if len(set(names)) != len(names):
        raise IntakeError("The XLSX contains duplicate workbook parts.")
    if any(member.flag_bits & 1 for member in members):
        raise IntakeError("Password-protected XLSX files are unsupported.")


def _workbook_sheets(archive):
    workbook = _xml(archive, "xl/workbook.xml")
    relations = _xml(archive, "xl/_rels/workbook.xml.rels")
    paths = {}
    for relation in relations.findall("{*}Relationship"):
        if (
            relation.get("TargetMode") != "External"
            and relation.get("Type", "").endswith("/worksheet")
        ):
            target = relation.get("Target", "")
            path = posixpath.normpath(
                target.removeprefix("/") if target.startswith("/") else "xl/" + target
            )
            if path.startswith("xl/") and "\\" not in path:
                paths[relation.get("Id")] = path
    sheets = {}
    for sheet in workbook.findall("{*}sheets/{*}sheet"):
        relation = sheet.get(_RELATION_ID) or sheet.get(_STRICT_RELATION_ID)
        name = sheet.get("name")
        if relation in paths and name:
            if name in sheets:
                raise IntakeError("Worksheet names must be unique.")
            sheets[name] = paths[relation]
    if not sheets:
        raise IntakeError("The workbook has no readable worksheets.")
    properties = workbook.find("{*}workbookPr")
    uses_1904 = properties is not None and properties.get("date1904") in {"1", "true"}
    return sheets, uses_1904


def _open_xlsx(data):
    if not data or len(data) > MAX_UPLOAD:
        raise IntakeError(f"Upload a nonempty file no larger than {MAX_UPLOAD // (1024*1024)} MB.")
    try:
        return ZipFile(io.BytesIO(data))
    except BadZipFile as error:
        raise IntakeError("XLSX files must be valid workbook archives.") from error


def list_sheets(data):
    """Return worksheet names in workbook order."""
    try:
        with _open_xlsx(data) as archive:
            _check_archive(archive)
            sheets, _ = _workbook_sheets(archive)
            return list(sheets)
    except (BadZipFile, NotImplementedError) as error:
        raise IntakeError("The XLSX archive could not be read.") from error


def _text(element):
    if element is None:
        return None
    parts = list(element.findall("{*}t"))
    parts.extend(element.findall("{*}r/{*}t"))
    return "".join(part.text or "" for part in parts)


def _styles(archive):
    if "xl/styles.xml" not in archive.namelist():
        return []
    root = _xml(archive, "xl/styles.xml")
    formats = {
        node.get("numFmtId"): node.get("formatCode", "")
        for node in root.findall("{*}numFmts/{*}numFmt")
    }
    kinds = []
    for style in root.findall("{*}cellXfs/{*}xf"):
        style_id = style.get("numFmtId", "0")
        custom = re.sub(r'"[^"]*"|\\.|\[[^\]]+\]', "", formats.get(style_id, "")).lower()
        has_date = style_id in {"14", "15", "16", "17", "22"} or bool(
            re.search(r"[yd]", custom)
        )
        has_time = style_id in {"18", "19", "20", "21", "22", "45", "47"} or bool(
            re.search(r"[hs]", custom)
        )
        kinds.append((has_date, has_time))
    return kinds


def _excel_date(serial, style, uses_1904):
    has_date, has_time = style
    epoch = datetime(1904, 1, 1) if uses_1904 else datetime(1899, 12, 31)
    if not uses_1904 and has_date and 60 <= serial < 61:
        raise IntakeError("The workbook contains the invalid Excel date February 29, 1900.")
    days = serial - 1 if not uses_1904 and serial >= 61 else serial
    try:
        moment = epoch + timedelta(days=days)
    except OverflowError as error:
        raise IntakeError("The workbook contains an out-of-range date.") from error
    if has_date:
        return moment.isoformat() if has_time or serial % 1 != 0 else moment.date().isoformat()
    return moment.time().isoformat()


def _xlsx_value(cell, strings, styles, uses_1904):
    kind = cell.get("t", "n")
    raw = cell.findtext("{*}v")
    if cell.find("{*}f") is not None and raw in (None, ""):
        raise IntakeError("A formula has no saved value. Recalculate and save it before upload.")
    if kind == "inlineStr":
        value = _text(cell.find("{*}is"))
    elif raw in (None, ""):
        return None
    elif kind == "s":
        try:
            if not raw.isascii() or not raw.isdecimal():
                raise ValueError
            value = strings[int(raw)]
        except (ValueError, IndexError) as error:
            raise IntakeError("The workbook contains an invalid shared string.") from error
    elif kind == "b":
        if raw not in ("0", "1"):
            raise IntakeError("The workbook contains an invalid boolean.")
        return raw == "1"
    elif kind == "e":
        raise IntakeError(f"A worksheet cell contains an Excel error ({raw[:30]}).")
    elif kind in {"str", "d"}:
        value = raw
    elif kind == "n":
        if len(raw) > 64 or not _XLSX_NUMBER.fullmatch(raw):
            raise IntakeError("The workbook contains an invalid number.")
        value = int(raw) if re.fullmatch(r"[+-]?[0-9]+", raw) else float(raw)
        if not math.isfinite(value):
            raise IntakeError("The workbook contains an out-of-range number.")
        style = cell.get("s")
        if style is not None:
            if len(style) > 8 or not style.isascii() or not style.isdecimal() or int(style) >= len(styles):
                raise IntakeError("The worksheet references an invalid cell format.")
            date_style = styles[int(style)]
            if any(date_style):
                value = _excel_date(float(value), date_style, uses_1904)
    else:
        raise IntakeError("The workbook contains an unsupported cell type.")
    if isinstance(value, str):
        if len(value) > MAX_CELL_LENGTH or "\x00" in value:
            raise IntakeError("A worksheet cell contains invalid text.")
        return value if value.strip() else None
    return value


def _worksheet(root, strings, styles, uses_1904):
    values = []
    width = 0
    text_size = 0
    for row in root.findall("{*}sheetData/{*}row"):
        sparse = {}
        last_column = -1
        for cell in row.findall("{*}c"):
            reference = cell.get("r")
            column = last_column + 1
            if reference:
                match = _CELL.fullmatch(reference)
                if match is None:
                    raise IntakeError("A worksheet cell has an invalid reference.")
                column = 0
                for letter in match[1]:
                    column = column * 26 + ord(letter) - ord("A") + 1
                column -= 1
            if column <= last_column:
                raise IntakeError("Worksheet cells must appear in column order.")
            last_column = column
            value = _xlsx_value(cell, strings, styles, uses_1904)
            if value is not None:
                if column >= MAX_COLUMNS:
                    raise IntakeError(f"Tables may have up to {MAX_COLUMNS:,} columns.")
                width = max(width, column + 1)
                if isinstance(value, str):
                    text_size += len(value.encode("utf-8"))
                    if text_size > MAX_UPLOAD:
                        raise IntakeError("The decoded worksheet text exceeds the table size limit.")
                sparse[column] = value
        if sparse:
            _limits(len(values), width)
            values.append(sparse)
    if not values:
        raise IntakeError("The worksheet has no header row.")
    columns = _headers([values[0].get(column) for column in range(width)])
    return {
        "columns": columns,
        "rows": [[row.get(column) for column in range(width)] for row in values[1:]],
    }


def _parse_xlsx(data, sheet):
    try:
        with _open_xlsx(data) as archive:
            _check_archive(archive)
            sheets, uses_1904 = _workbook_sheets(archive)
            name = sheet if sheet is not None else next(iter(sheets))
            if name not in sheets:
                raise IntakeError(f"Worksheet {name!r} was not found.")
            strings = []
            if "xl/sharedStrings.xml" in archive.namelist():
                root = _xml(archive, "xl/sharedStrings.xml")
                strings = [_text(item) for item in root.findall("{*}si")]
            return _worksheet(_xml(archive, sheets[name]), strings, _styles(archive), uses_1904)
    except (BadZipFile, NotImplementedError) as error:
        raise IntakeError("The XLSX archive could not be read.") from error


def parse(data, filename, sheet=None):
    """Read a UTF-8 CSV or an XLSX/XLSM worksheet into a table of JSON-safe scalars."""
    if not data or len(data) > MAX_UPLOAD:
        raise IntakeError(f"Upload a nonempty file no larger than {MAX_UPLOAD // (1024*1024)} MB.")
    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        if sheet is not None:
            raise IntakeError("Only XLSX and XLSM workbooks have named worksheets.")
        return _parse_csv(data)
    if extension in {".xlsx", ".xlsm"}:
        return _parse_xlsx(data, sheet)
    raise IntakeError("Choose a CSV, XLSX or XLSM file.")


def _type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if _DATE.fullmatch(value):
        try:
            if "T" in value:
                datetime.fromisoformat(value)
                return "datetime"
            date.fromisoformat(value)
            return "date"
        except ValueError:
            pass
    return "string"


def profile(table, preview_rows=20):
    """Return schema, counts, and a bounded preview without changing input values."""
    columns = table["columns"]
    rows = table["rows"]
    schema = []
    for index, name in enumerate(columns):
        types = set()
        nulls = 0
        for row in rows:
            if row[index] is None:
                nulls += 1
            else:
                types.add(_type(row[index]))
        if types == {"integer", "number"}:
            types = {"number"}
        kind = next(iter(types)) if len(types) == 1 else "mixed" if types else "unknown"
        schema.append({"name": name, "type": kind, "nulls": nulls})
    return {
        "columns": schema,
        "row_count": len(rows),
        "column_count": len(columns),
        "null_count": sum(column["nulls"] for column in schema),
        "duplicate_count": len(rows) - len({tuple((type(v), v) for v in row) for row in rows}),
        "preview": {"columns": columns, "rows": rows[:preview_rows]},
    }


def _csv_cell(value):
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


def csv_bytes(table):
    """Export UTF-8 CSV, neutralizing strings with spreadsheet formula prefixes."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(map(_csv_cell, table["columns"]))
    writer.writerows(map(_csv_cell, row) for row in table["rows"])
    return buffer.getvalue().encode("utf-8")
