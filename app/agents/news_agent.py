from datetime import datetime, timedelta
from app.state.store import load_state, save_state
import finnhub, os
from dotenv import load_dotenv


load_dotenv()

# Calculate dynamic dates (6 months ago to today) in YYYY-MM-DD format
today = datetime.now()
month = today.month - 6
if month <= 0:
    month += 12
    year = today.year - 1
else:
    year = today.year
six_months_ago = today.replace(year=year, month=month)
from_date = six_months_ago.strftime("%Y-%m-%d")
to_date = today.strftime("%Y-%m-%d")

class NewsAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)

        news = []

        for ticker in state["ticker"]:
            # Fetch news from Finnhub
            finnhub_client = finnhub.Client(api_key=os.getenv("FINNHUB_API_KEY"))
            result = finnhub_client.company_news(ticker, from_date, to_date)
            
            news.append({
                "company": ticker,
                "news": result
            })

        if not news:
            print("No news found for the given tickers.")
        else:
            print("News fetched successfully.")

        state["news_sentiment"] = news
        await save_state(state_id, state)
