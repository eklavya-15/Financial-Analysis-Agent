from pydantic import BaseModel
from typing import List
import httpx
from app.state.store import load_state, save_state

class RouteAgentResponse(BaseModel):
    agents: List[str]
    companies: List[str]

def get_router_agent():
    from agents import Agent

    return Agent(
        name="Router_Agent",
        instructions=INSTRUCTIONS,
        output_type=RouteAgentResponse,
        model="gpt-4o-mini",
    )

def get_runner():
    from agents import Runner
    return Runner

async def resolve_ticker(company: str) -> str:
    url = "https://query2.finance.yahoo.com/v1/finance/search"
    params = {"q": company, "quotesCount": 1}
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Referer": "https://finance.yahoo.com/"
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=10) as client:
            r = await client.get(url, params=params)
            r.raise_for_status()
            data = r.json()
            return data["quotes"][0]["symbol"]
    except Exception:
        # Critical: NEVER raise → return fallback
        return company.upper()


INSTRUCTIONS = """
    You are an intent routing agent for a financial analysis system.
    Always have both the agents.

    Your job is to:
    1. Decide which specialized agents are required to answer the user's query.
    2. Extract company names mentioned in the query.

    ALLOWED AGENTS: "quant", "news"

    Return Allowed Agents and Company names.
"""

router_agent = get_router_agent()
Runner = get_runner()

async def route(task:str, state_id:str) -> list[str]:
    state = await load_state(state_id)
    ctx = state.conversation_context

    response = await Runner.run(router_agent, task, max_turns=3)
    
    resp:RouteAgentResponse = response.final_output
    print(resp)

    tickers = []
    mapping = {} 

    for company_name in resp.companies:
        name_str = company_name.strip()
        if name_str in mapping:
            tickers.append(mapping[name_str])
            continue

        resolved = await resolve_ticker(name_str)  
        mapping[name_str] = resolved
        tickers.append(resolved)

    state.companies = resp.companies
    state.ticker = tickers

    state.conversation_context["companies"] = state.companies
    # print(mapping)
    await save_state(state_id, state)

    return resp.agents

