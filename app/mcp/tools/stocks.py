import yfinance as yf
import logging

logger = logging.getLogger(__name__)
logger.info("Stocks tools module initialized")

def get_stock_quote(ticker: str) -> dict:
    logger.info(f"Fetching stock quote for ticker: {ticker}")
    stock = yf.Ticker(ticker)
    quote = stock.info
    logger.info(f"Successfully fetched stock quote for {ticker}")
    return quote

def get_balance_sheet(ticker: str, year: int) -> dict:
    logger.info(f"Fetching balance sheet for ticker: {ticker}, year: {year}")
    stock = yf.Ticker(ticker)
    balance_sheet = stock.financials.to_dict()
    logger.info(f"Successfully fetched balance sheet for {ticker}")
    return balance_sheet
