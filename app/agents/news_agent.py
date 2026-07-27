import asyncio
from app.persistence.api import save_state
from app.utils.news_filter.finnub_news_filter import get_filtered_company_events
from app.schemas.schema_state import AgentState


class NewsAgent:
    async def run(self, state_id: str, state: AgentState):
        state.state = "News Collection"
        ctx = state.conversation_context
        
        tickers = state.ticker   

        async def fetch_for_ticker(ticker: str):
            events = await get_filtered_company_events(
                ticker=ticker,
                keep_alive_delay=0.5  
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

        ctx["news_events"] = all_ticker_news  # updating conversation context
        state.news_events = all_ticker_news
        print(all_ticker_news[:2])  
        await save_state(state_id, state)

        print(f"News Agent completed successfully. \n{len(all_ticker_news)} companies processed. \nNews events collected: {sum(len(item['news']) for item in all_ticker_news)}")