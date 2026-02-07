import asyncio
from app.state.store import load_state, save_state
from app.utils.news_filter.finnub_news_filter import get_filtered_company_events


class NewsAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)

        tickers = state.ticker  

        async def fetch_for_ticker(ticker: str):
            events = await get_filtered_company_events(
                ticker=ticker,
                keep_alive_delay=0.5  # websocket keep-alive
            )
            return {
                "company": ticker,
                "news": events
            }

        # Fetch all tickers concurrently
        news_results = await asyncio.gather(
            *(fetch_for_ticker(t) for t in tickers),
            return_exceptions=True
        )

        # Filter out failures
        news = []
        for result in news_results:
            if isinstance(result, Exception):
                print("News fetch error:", result)
                continue
            news.append(result)

        state.news_sentiment = news
        await save_state(state_id, state)

        print(f"NewsAgent completed. {len(news)} companies processed.")
