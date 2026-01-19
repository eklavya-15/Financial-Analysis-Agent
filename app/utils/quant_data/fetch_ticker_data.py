import yfinance as yf
import logging
import asyncio
from app.utils.quant_data.yahoo_ticker_data_normalizer import QuantDataNormalizer
logger = logging.getLogger(__name__)

# Remove the @mcp.tool decorators and make these pure functions
async def get_stock_quote(ticker: str) -> dict:
    """Pure async function to get stock quote"""
    logger.info(f"Fetching stock quote for ticker: {ticker}")
    
    def _fetch():
        stock = yf.Ticker(ticker)
        return stock.info
    
    quote = await asyncio.to_thread(_fetch)
    logger.info(f"Successfully fetched stock quote for {ticker}")
    return quote

async def get_balance_sheet(ticker: str, year: int) -> dict:
    """Pure async function to get balance sheet"""
    
    def _fetch():
        df = yf.Ticker(ticker).financials
        # df = df.copy()
        # df.index = df.index.astype(str)
        # df.columns = df.columns.astype(str)

        # return df.to_dict(orient="index")
        raw_dict = df.to_dict(orient="index")
        
        # 3. Apply Normalization Layer
        clean_dict = QuantDataNormalizer.normalize_dict(raw_dict)
        
        summary_json = QuantDataNormalizer.summarize_metrics(clean_dict)
        
        return summary_json
    
    balance_sheet = await asyncio.to_thread(_fetch)
    return balance_sheet