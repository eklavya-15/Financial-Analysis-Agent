from app.state.store import load_state, save_state
from app.utils.quant_data.fetch_ticker_data import get_balance_sheet
from app.utils.excel_export import save_balance_sheet_to_excel


class QuantAgent:
    async def run(self, state_id: str):
        state = await load_state(state_id)

        metrics = {}

        for ticker in state["ticker"]:
            normalised_data_bs = await get_balance_sheet(ticker, 2024)
            metrics[ticker] = normalised_data_bs

            # path = save_balance_sheet_to_excel(company, bs)

        state["financial_metrics"] = metrics
        await save_state(state_id, state)
