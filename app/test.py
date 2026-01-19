import yfinance as yf
import httpx
import asyncio
from app.utils.quant_data.fetch_ticker_data import get_balance_sheet, get_stock_quote


stock = yf.Ticker("ADANIENSOL.NS")

print(type(stock.financials))

# async def resolve_ticker(company: str) -> str:
#     url = "https://query2.finance.yahoo.com/v1/finance/search"
#     params = {"q": company, "quotesCount": 1}

#     async with httpx.AsyncClient() as client:
#         r = await client.get(url, params=params)
#         print(f"Response status: {r.status_code}")
#         print(f"Response text: {r.text}")
#         if r.status_code != 200:
#             raise Exception(f"API request failed with status {r.status_code}")
#         data = r.json()

#     return data["quotes"][0]["symbol"]

async def main():
    # Example usage
    ticker = await get_balance_sheet("M&M-BL.NS",2024)
    print(f"Ticker: {ticker}")

if __name__ == "__main__":
    asyncio.run(main())
