from app.persistence.api import save_state
from app.utils.quant_data.quant_function import analyze_company
from app.schemas.schema_state import AgentState

class QuantAgent:
    async def run(self, state_id: str, state: AgentState):
        state.state = "Financial Analysis"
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
            print("Quant Agent completed successfully.")

        state.financial_metrics = metrics
        await save_state(state_id, state)
