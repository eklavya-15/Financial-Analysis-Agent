from app.persistence.api import save_state
from app.utils.quant_data.quant_function import analyze_company
from app.utils.quant_data.metrics_dump import dump_metrics_snapshot
from app.schemas.schema_state import AgentState
from app.utils.llm import chat
import json

system_prompt = """
    You are a financial data summarization assistant.

    Your task is to convert structured quantitative financial analysis into a concise, factual "Financial Highlights" section for an AI investment assistant.

    Guidelines:
    - Only use the provided data.
    - Never invent or infer values.
    - Prioritize business significance over statistical details.
    - Mention metric movements only if they are meaningful.
    - Always mention any flagged metrics.
    - Keep the output between 120 and 200 words.
    - Use clear business language suitable for investors.
    - Avoid repeating the same information.
    - Do not mention internal fields such as metric names, z-scores, means, standard deviations, or JSON keys unless they provide meaningful investment insight.
    - Do not provide investment advice or recommendations.
    - End with a one-sentence overall financial takeaway.

    Structure the output using the following sections:

    Financial Highlights
    • Revenue
    • Profitability
    • Cash Flow
    • Balance Sheet & Liquidity
    • Valuation
    • Overall Takeaway

    Formatting:
    - Use short bullet points.
    - Each bullet should be one sentence.
    - Be concise and information-dense.
"""
user_prompt = """
    Generate the Financial Highlights section from the following quantitative financial analysis.

    Focus on:
    - Revenue trends
    - Margin changes
    - Profitability
    - Cash flow
    - Leverage and liquidity
    - Valuation
    - Any flagged metrics

    Prioritize the most important developments for investors.

    Quantitative Analysis:

    {financial_metrics}
""" 

class QuantAgent:
    async def run(self, state_id: str, state: AgentState):
        state.state = "Financial Analysis"
        # ctx = state.conversation_context
        metrics = {}
        ai_financial_highlights = ""

        for ticker in state.ticker:
            final_data = await analyze_company(ticker)
            metrics[ticker] = final_data
  
        # try:
        #     dump_metrics_snapshot(metrics)
        # except Exception:
        #     pass

        if not metrics:
            metrics = {"error": "No financial data found."}
        else:
            metrics_json = json.dumps(metrics, default=str)
            response = await chat(system=system_prompt, user_query=user_prompt.format(financial_metrics=metrics_json))
            ai_financial_highlights = response.choices[0].message.content.strip()
            # print("Quant Agent completed successfully.")

        print("AI Financial Highlights:\n", ai_financial_highlights)
        print("Financial Metrics Snapshot:\n", metrics)
        state.ai_financial_highlights = ai_financial_highlights
        state.financial_metrics = metrics
        await save_state(state_id, state)
