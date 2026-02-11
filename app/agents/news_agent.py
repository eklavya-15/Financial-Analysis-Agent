import asyncio
from app.state.store import load_state, save_state
from app.utils.news_filter.finnub_news_filter import get_filtered_company_events


class NewsAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)
        ctx = state.conversation_context
        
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
        all_ticker_news = []
        for result in news_results:
            if isinstance(result, Exception):
                print("News fetch error:", result)
                continue
            all_ticker_news.append(result)

        state.news_events = all_ticker_news
        ctx["news_events"] = all_ticker_news
        await save_state(state_id, state)

        print(f"NewsAgent completed. {len(all_ticker_news)} companies processed.")