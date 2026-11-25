"""Render a Report as CSV, Excel or PDF from the same rows shown on screen."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from app.reports.definitions import Params, Report
from app.reports.pdf import inr, table_pdf
from app.utils.decimals import money, plain

MEDIA = {"csv": "text/csv; charset=utf-8",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "pdf": "application/pdf"}


def _safe(value):
    """Stop spreadsheet formula injection from user-entered text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _total_row(report: Report) -> dict | None:
    if not report.totals or not report.rows:
        return None
    return {**report.totals, report.columns[0][0]: "TOTAL"}


def _cell(value, kind: str):
    if value is None:
        return None
    if kind == "money" and isinstance(value, Decimal):
        return money(value)
    return _safe(value)


def _table(report: Report) -> list[list]:
    total = _total_row(report)
    rows = [*report.rows, *([total] if total else [])]
    return [[_cell(row.get(key), kind) for key, _, kind in report.columns] for row in rows]


def to_csv(report: Report) -> bytes:
    frame = pd.DataFrame(_table(report), columns=[h for _, h, _ in report.columns], dtype=object)
    return frame.to_csv(index=False).encode("utf-8-sig")


def to_xlsx(report: Report, params: Params) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = report.title[:31]
    sheet.append([report.title])
    sheet.append([f"Period: {params.date_from:%d-%m-%Y} to {params.date_to:%d-%m-%Y}"])
    sheet.append([h for _, h, _ in report.columns])
    sheet["A1"].font = Font(bold=True, size=13)
    for cell in sheet[3]:
        cell.font = Font(bold=True)
    for values in _table(report):
        sheet.append(values)
        for cell, (_, _, kind) in zip(sheet[sheet.max_row], report.columns):
            if kind in ("money", "pct"):
                cell.number_format = "#,##0.00"
            elif kind == "date":
                cell.number_format = "DD-MM-YYYY"
    for index, (_, heading, _) in enumerate(report.columns):
        letter = sheet.cell(row=3, column=index + 1).column_letter
        sheet.column_dimensions[letter].width = max(12, len(heading) + 3)
    sheet.freeze_panes = "A4"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _text(value, kind: str) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return f"{value:%d-%m-%Y}"
    if isinstance(value, (Decimal, int)):
        if kind == "money":
            return inr(Decimal(value))
        return plain(Decimal(value))
    return str(value)


def to_pdf(report: Report, params: Params) -> bytes:
    total = _total_row(report)
    rows = [*report.rows, *([total] if total else [])]
    body = [[_text(row.get(k), kind) for k, _, kind in report.columns] for row in rows]
    return table_pdf(report.title, f"Period: {params.date_from:%d-%m-%Y} to {params.date_to:%d-%m-%Y}. Amounts in INR.",
                     [h for _, h, _ in report.columns], body,
                     [kind in ("money", "qty", "pct") for _, _, kind in report.columns], report.note)
