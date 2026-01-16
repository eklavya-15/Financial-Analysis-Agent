from app.mcp.client import mcp_client
from app.state.store import load_state, save_state
from app.utils.llm import chat
import logging

SYSTEM = "Summarize recent supply chain news with sentiment and date."

class NewsAgent:
    """News Analysis Agent."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def run(state_id: str):
        state = load_state(state_id)

        news = []
        for c in state["companies"]:
            resp = chat(SYSTEM, f"News about {c}")
            news.append({
                "company": c,
                "summary": resp.choices[0].message.content
            })

        state["news_sentiment"] = news
        save_state(state_id, state)