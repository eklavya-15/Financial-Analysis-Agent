import asyncio
from app.persistence.api import save_state
from prev_finnhub_new_filter.finnub_news_filter import get_filtered_company_events
from app.utils.news_filter.news_pipeline2 import run_pipeline
from app.schemas.schema_state import AgentState
from app.utils.llm import chat

class NewsAgent:
    async def run(self, state_id: str, state: AgentState):
        state.state = "News Collection"
        # ctx = state.conversation_context
        
        tickers = state.ticker   

        async def fetch_for_ticker(ticker: str):
            result = await run_pipeline(ticker=ticker)
            print(result)  # Debugging line
            data = result.to_dict()
            return {
                "company": ticker,
                "news": data["news"]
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

        ai_news_insights = await chat(
            system="You are a financial news analyst. Summarize the key insights from the following news events.",
            user_query=f"News events: {all_ticker_news}"
        )
    
        ai_news_insights = ai_news_insights.choices[0].message.content.strip()

        state.news_events = all_ticker_news
        state.ai_news_insights = ai_news_insights
        # print(all_ticker_news)  # Debugging line
        print("AI News Insights:\n", ai_news_insights)  # Debugging line
        await save_state(state_id, state)

        # print(f"News Agent completed successfully. \n{len(all_ticker_news)} companies processed. \nNews events collected: {sum(len(item['news']) for item in all_ticker_news)}")