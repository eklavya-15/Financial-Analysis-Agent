from dataclasses import asdict
from app.state.store import load_state, save_state
from app.utils.report_structured_ouptut import generate_structured_report
from app.utils.llm import chat
import json

SCHEMA_HINT = {
    "summary": "string",
    "financial_comparison": [
        {"company": "string", "revenue_summary": "string", "key_insight": "string"}
    ],
    "news_impact": [
        {"company": "string", "summary": "string", "financial_impact": "string"}
    ],
    "scores": [
        {
            "company": "string",
            "score": "integer (1–100)",
            "rationale": [
                {"text": "string", "supports": ["string"]}
            ]
        }
    ],
    "outlooks": [
        {"company": "string", "outlook": "Bullish | Neutral | Bearish"}
    ],
    "confidence": "High | Medium | Low"
}

class Synthesizer:
    async def run(self, state_id: str):
        state = await load_state(state_id)
        SYSTEM = f"""
                You are a financial analysis engine that produces structured analyst judgements.

                User Query:
                {state.task}

                Output Schema:
                {json.dumps(SCHEMA_HINT, indent=2)}

                Input:
                - financials: deterministic metrics computed by code
                - news events: factual business events with dates

                Rules:
                - Use ONLY the provided JSON data.
                - Do NOT invent numbers, events, or causes.
                - If data is missing, explicitly state that.
                - Attribute impact only when timing aligns (event date ↔ metric period).
                - Be concise and analytical.
                - Output MUST be valid JSON conforming exactly to the provided schema.
                - Do NOT include explanations, markdown, or natural language commentary.

                Your responsibility:
                - Produce per-company scores (0–100)
                - Determine outlook (Bullish | Neutral | Bearish)
                - Provide brief, evidence-backed rationales
            """
        report = await generate_structured_report(
            system=SYSTEM,
            payload=json.dumps({
                "financials": state.financial_metrics,
                "events": state.news_events
            })
        )

        final_report = asdict(report)
        state.draft_report = final_report
        print("Generated structured report:", final_report)
        outlook_map = {
            o["company"]: o["outlook"]
            for o in final_report["outlooks"]
        }

        ctx = state.conversation_context
        for score in final_report["scores"]:
            company = score["company"]
            ctx["analyst_judgements"][company] = {
                "score": score["score"],
                "outlook": outlook_map.get(company),
                "rationale": score["rationale"]
            }

        await save_state(state_id, state)
