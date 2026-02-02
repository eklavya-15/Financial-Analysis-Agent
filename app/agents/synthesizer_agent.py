from app.state.store import load_state, save_state
from app.utils.llm import chat
import json

class Synthesizer:
    async def run(self, state_id: str):
        state = await load_state(state_id)

        SYSTEM = f"""
            You are a senior financial analyst.

            User Query:
            {state["task"]}

            Rules:
            - Use ONLY the provided JSON data.
            - Do not invent numbers.
            - If data is missing, explicitly say so.
            - Compare companies if multiple are present.
            - Be analytical, not verbose.

            Return your report in this format:

            SUMMARY:
            <2–3 lines>

            FINANCIAL COMPARISON:
            - Company: ...
            Revenue: ...
            Key Financial Insight: ...

            NEWS IMPACT:
            - Company: ...
            News Summary: ...
            Financial Impact: ...

            SCORE (0–100):
            - Company: Score

            OUTLOOK:
            Bullish | Neutral | Bearish
            Explain why.

            CONFIDENCE:
            High | Medium | Low
            Explain what limits confidence.
        """

        resp = await chat(
            SYSTEM,
            json.dumps({
                "financials": state["financial_metrics"],
                "news": state["news_sentiment"]
            })
        )
        print("Synthesizer ran successfully.")
        state["draft_report"] = resp.choices[0].message.content
        await save_state(state_id, state)
