from app.state.store import load_state, save_state
from app.utils.llm import chat
import logging

SYSTEM_PROMPT = "Summarize recent supply chain news with sentiment and date."

class QuantAgent:
    """ Quant Analysis Agent """
    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def run(state_id: str):
        logger = logging.getLogger(__name__)
        logger.info("Starting QuantAgent run")
        state = load_state(state_id)
        logger.info(f"Loaded state for state_id: {state_id}")

        news = []
        for c in state["companies"]:
            logger.info(f"Processing company: {c}")
            resp = chat(SYSTEM_PROMPT, f"News about {c}")
            news.append({
                "company": c,
                "summary": resp.choices[0].message.content
            })
            logger.info(f"Processed company: {c}")

        state["news_sentiment"] = news
        logger.info("Saving state with news sentiment")
        save_state(state_id, state)
        logger.info("QuantAgent run completed")
