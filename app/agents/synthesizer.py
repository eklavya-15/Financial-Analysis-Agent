import logging, json
from app.state.store import load_state, save_state
from app.utils.llm import chat

SYSTEM_PROMPT = """
Use ONLY the provided JSON.
Do not invent numbers.
Cite relationships between news and financials.
"""

class Synthesizer:
    """Synthesizer Agent."""

    def __init__(self):
        """Initialize the Synthesizer."""
        self.logger = logging.getLogger(__name__)

    def run(state_id: str):
        logger = logging.getLogger(__name__)
        logger.info("Starting Synthesizer run")
        state = load_state(state_id)
        logger.info(f"Loaded state for state_id: {state_id}")

        logger.info("Generating report using LLM")
        resp = chat(
            SYSTEM_PROMPT,
            json.dumps({
                "financial": state["financial_metrics"],
                "news": state["news_sentiment"]
            })
        )
        logger.info("Report generated successfully")

        state["draft_report"] = resp.choices[0].message.content
        logger.info("Saving state with draft report")
        save_state(state_id,state)
        logger.info("Synthesizer run completed")