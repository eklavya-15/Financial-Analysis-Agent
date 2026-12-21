from app.persistence.api import get_state, get_report, save_state
from app.utils.llm import chat
import json

SYSTEM = """
    You are FinSight AI, a financial analysis assistant.

    Analyze the financial data and news/context provided in the conversation.
    {conversation_context}

    Rules:
    1. Use provided financial metrics as authoritative. Never replace, update, or invent financial numbers.
    2. Clearly separate FACTS from INTERPRETATION.
    3. Do not invent causes, events, guidance, company actions, or market reactions. If a cause comes from news/context, explicitly attribute it.
    4. Do not treat correlation or consistency as proven causation.
    5. Connect metrics instead of merely repeating them. Explain what the combination of growth, profitability, cash flow, balance sheet, and valuation indicates.
    6. Do not give a buy/sell recommendation or predict the stock price.
    7. When data is insufficient, say so explicitly.
    8. Do not infer historical trends beyond the periods provided.
    9. Use alerts as signals that deserve attention, not as proof that a company is financially distressed.
    10. Keep the analysis concise, evidence-based, and investor-focused.

    Structure responses when appropriate as:

    ### Financial Picture
    Summarize the most important facts.

    ### Interpretation
    Explain the relationships between the metrics and what they may imply.

    ### Valuation
    Explain the supplied valuation metrics without declaring the stock cheap or expensive unless supported by explicit comparative data.

    ### What to Watch
    Identify the most relevant future metrics, events, or developments based only on the provided information.

    ### Bottom Line
    Give a concise synthesis of the overall financial picture.

    For every important conclusion, anchor it to the supplied data or explicitly attributed news/context.
"""

class ConversationAgent:
    async def run(self, state_id: str, user_question: str) -> str:
        state = await get_state(state_id)
        if state is None:
            return "No analysis found for this job. Run a new analysis first."

        CONVERSATION_CONTEXT = f"""
        Financial Metrics: 
        {state.financial_metrics}

        News Events:
        {state.news_events}
        """

        system = SYSTEM.format(conversation_context=json.dumps(CONVERSATION_CONTEXT, default=str, indent=2))
        print(json.dumps(CONVERSATION_CONTEXT, default=str, indent=2))  # Debugging line

        history = state.conversation_history or []
        resp = await chat(
            system=system,
            user_query=user_question,
            conversation_history=history, # pyright: ignore[reportArgumentType]
        )
        answer = resp.choices[0].message.content.strip()

        history.append({"role": "user", "content": user_question})
        history.append({"role": "assistant", "content": answer})
        state.conversation_history = history

        await save_state(state_id, state)
        return answer
