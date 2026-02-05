import asyncio
from datetime import datetime, timedelta
from app.state.store import load_state, save_state
import finnhub, os
from dotenv import load_dotenv

load_dotenv()

today = datetime.now()
six_months_ago = today - timedelta(days=180)
from_date = six_months_ago.strftime("%Y-%m-%d")
to_date = today.strftime("%Y-%m-%d")

class NewsAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)
        news = []

        finnhub_client = finnhub.Client(api_key=os.getenv("FINNHUB_API_KEY"))

        for ticker in state.ticker:
            def fetch():
                return finnhub_client.company_news(ticker, from_date, to_date)

            result = await asyncio.to_thread(fetch)

            news.append({
                "company": ticker,
                "news": result
            })

        if not news:
            print("No news found for the given tickers.")
        else:
            print(len(news), "news items fetched.")
            print("News fetched successfully.")

        state.news_sentiment = news
        await save_state(state_id, state)
