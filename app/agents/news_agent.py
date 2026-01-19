from app.state.store import load_state, save_state
from app.utils.llm import chat

SYSTEM = """
You are a financial news extractor.

For the given company, extract the most important recent news events.

Rules:
- Do NOT judge sentiment.
- Do NOT give opinions.
- Do NOT explain impact.
- Only extract factual events with dates.

Return ONLY JSON in this format:

[
  {
    "date": "YYYY-MM-DD",
    "headline": "...",
    "event": "..."
  }
]
"""

class NewsAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)

        news = []

        for company in state["companies"]:
            resp = await chat(
                SYSTEM,
                f"Company: {company}\nExtract major financial and business news from the last 60 days."
            )

            news.append({
                "company": company,
                "events": resp.choices[0].message.content
            })

        state["news_sentiment"] = news
        await save_state(state_id, state)
