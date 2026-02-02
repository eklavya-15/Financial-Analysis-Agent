from openpyxl import Workbook
from pathlib import Path
import pandas as pd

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

def save_all_stock_data_to_excel(ticker: str, stock_data: dict):
    """
    Save all stock data into an Excel file with multiple sheets.
    """
    downloads = Path.home() / "Downloads"
    file_path = downloads / f"{ticker}_all_data.xlsx"

    wb = Workbook()

    # Remove default sheet
    wb.remove(wb.active)

    for sheet_name, data in stock_data.items():
        ws = wb.create_sheet(title=sheet_name)
        if isinstance(data, dict):
            # For dict data like info, balance sheet
            ws.append(["Key", "Value"])
            for key, value in data.items():
                ws.append([key, str(value)])
        elif isinstance(data, pd.DataFrame):
            # For DataFrame data like history, financials
            for r, row in enumerate(data.to_records(index=True), 1):
                if r == 1:
                    ws.append(list(row))
                else:
                    ws.append(list(row))
        else:
            # Fallback
            ws.append([str(data)])

    wb.save(file_path)
    return str(file_path)
