"""Shared OpenPyXL formatting helpers for the Excel reports."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
LABEL_FILLS = {
    "Correct": PatternFill("solid", fgColor="D9F2DC"),
    "Weak": PatternFill("solid", fgColor="FFF1C7"),
    "Incorrect": PatternFill("solid", fgColor="F9D6D5"),
    "Critical": PatternFill("solid", fgColor="F4B6B5"),
    "High": PatternFill("solid", fgColor="F9D6D5"),
    "Medium": PatternFill("solid", fgColor="FFF1C7"),
}
WRAP_COLUMNS = {"customer_query", "chatbot_response", "expected_response", "error_explanation",
                "Notice", "Finding", "Value", "rule_flags"}


def _format_sheet(ws: Worksheet, df: pd.DataFrame) -> None:
    """Bold headers, widths, filters, frozen header, number formats and label highlighting."""
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions

    for idx, col in enumerate(df.columns, start=1):
        letter = get_column_letter(idx)
        if col in WRAP_COLUMNS:
            width = 60
        else:
            longest = max([len(str(col))] + [len(str(v)) for v in df[col].head(300)])
            width = min(max(10, longest + 2), 40)
        ws.column_dimensions[letter].width = width
        is_pct = "pct" in col.lower() or "rate" in col.lower() or col.lower().endswith("%")
        for row in range(2, ws.max_row + 1):
            cell = ws.cell(row=row, column=idx)
            if col in WRAP_COLUMNS:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(cell.value, float):
                cell.number_format = "0.0" if is_pct or "score" in col.lower() else "0.000"
            elif isinstance(cell.value, int) and not isinstance(cell.value, bool):
                cell.number_format = "#,##0"

        rng = f"{letter}2:{letter}{max(ws.max_row, 2)}"
        if col in {"quality_status", "predicted_quality", "severity", "Quality", "Severity"}:
            for label, fill in LABEL_FILLS.items():
                ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{label}"'], fill=fill))
        if is_pct or col in {"quality_score", "risk_score"}:
            ws.conditional_formatting.add(
                rng, ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="F8A5A3")
                if "fail" in col.lower() or col == "risk_score" else
                ColorScaleRule(start_type="min", start_color="F8A5A3", mid_type="percentile", mid_value=50,
                               mid_color="FFF1C7", end_type="max", end_color="B7E1BD"))


def write_formatted_sheets(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    """Write several DataFrames to one workbook and apply professional formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name[:31], index=False)
    wb = load_workbook(path)
    for name, frame in sheets.items():
        _format_sheet(wb[name[:31]], frame)
    wb.save(path)
