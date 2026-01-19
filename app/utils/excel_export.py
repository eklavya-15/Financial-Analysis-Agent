from openpyxl import Workbook
from pathlib import Path

def save_balance_sheet_to_excel(company: str, balance_sheet: dict):
    """
    Save balance sheet dict from yfinance into an Excel file in Downloads folder.
    """

    downloads = Path.home() / "Downloads"
    file_path = downloads / f"{company}_balance_sheet.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Balance Sheet"

    # Header
    ws.append(["Metric", "Year", "Value"])

    for metric, year_values in balance_sheet.items():
        for year, value in year_values.items():
            ws.append([metric, str(year), value])

    wb.save(file_path)

    return str(file_path)
