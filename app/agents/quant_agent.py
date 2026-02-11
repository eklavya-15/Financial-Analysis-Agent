from app.state.store import load_state, save_state
from app.utils.quant_data.quant_function import analyze_company

class QuantAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)
        ctx = state.conversation_context
        metrics = {}

        for ticker in state.ticker:
            final_data = await analyze_company(ticker)
            metrics[ticker] = final_data
            ctx["financial_metrics"][ticker] = final_data

        if not metrics:
            metrics = {"error": "No financial data found."}
        else:
            print(metrics)
            print("Financial Agent completed successfully.")

        state.financial_metrics = metrics
        await save_state(state_id, state)
