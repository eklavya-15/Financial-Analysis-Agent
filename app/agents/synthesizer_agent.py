from dataclasses import asdict
from typing import List, Literal, Any
from app.persistence.api import save_state, save_report
from app.utils.report_structured_ouptut import generate_structured_report
from app.schemas.schema_state import AgentState
from app.schemas.schema_report import CompanyOutlook, ReportSchema
import json

SCHEMA_HINT = {
    "summary": "string",
    "financial_comparison": [
        {
            "company": "string",
            "growth": {
                "revenue_qoq": "+0.00%",
                "revenue_yoy": "+0.00%"
            },
            "profitability": {
                "gross_margin": "0.00%",
                "operating_margin": "0.00%",
                "net_margin": "0.00%"
            },
            "cash_flow": {
                "fcf_margin": "0.00%",
                "trend": "string"
            },
            "balance_sheet": {
                "net_debt_equity": "0.00x",
                "interest_coverage": "0.0x"
            },
            "valuation": {
                "forward_pe": 0.0,
                "ev_ebitda": 0.0
            },
            "highlights": ["string"]
        }
    ],
    "news_impact": [
        {
            "event_type": "Earnings | Guidance | Product | AI | M&A | Leadership | Lawsuit | Regulation | Macro | Supply Chain | Capital Allocation | Partnership | Investment | Cybersecurity",
            "importance": 0,
            "date": "YYYY-MM-DD",
            "headline": "string",
            "summary": "string",
            "source": "string"
        }
    ],
    "scores": [
        {
            "company": "string",
            "score": "integer (0–100)",
            "rationale": [
                {"text": "<= 40 words", "supports": ["string"]}
            ]
        }
    ],
    "outlooks": [
        {"company": "string", "outlook": "Bullish | Neutral | Bearish"}
    ],
    "confidence": "High | Medium | Low"
}


ALLOWED_OUTLOOKS = {"Bullish", "Neutral", "Bearish"}


def _derive_outlook_from_score(score: int) -> Literal["Bullish", "Neutral", "Bearish"]:
    if score >= 70:
        return "Bullish"
    if score >= 40:
        return "Neutral"
    return "Bearish"


def _clamp(n: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(n)))


def _normalize_report(report: ReportSchema) -> ReportSchema:
    """Ensure deterministic, UI-friendly, and validated content within schema.

    - Clamp scores into [0, 100]
    - Trim rationale items to max 3 each with bounded text/supports
    - Sort scores descending
    - Ensure an outlook for every scored company (derive if missing)
    - Filter outlooks to allowed set only
    """
    # Clamp and trim rationale
    for s in report.scores:
        s.score = _clamp(s.score, 0, 100)
        # Limit rationale items
        if s.rationale:
            # Trim list size
            s.rationale = s.rationale[:3]
            # Bound text length and supports count
            for r in s.rationale:
                if isinstance(r.text, str) and len(r.text) > 280:
                    r.text = r.text[:280]
                if isinstance(r.supports, list):
                    # Keep concise, drop empties
                    r.supports = [x for x in r.supports if isinstance(x, str) and x.strip()][:3]

    # Sort scores by descending score, then company asc for determinism
    report.scores.sort(key=lambda x: (-x.score, x.company))

    # Ensure outlooks cover all scored companies
    existing = {o.company: o for o in report.outlooks}
    needed: List[CompanyOutlook] = []
    for s in report.scores:
        co = existing.get(s.company)
        if not co or co.outlook not in ALLOWED_OUTLOOKS:
            needed.append(CompanyOutlook(company=s.company, outlook=_derive_outlook_from_score(s.score)))

    # Merge keeping deterministic order by score list
    outlook_map = {o.company: o for o in report.outlooks if o.outlook in ALLOWED_OUTLOOKS}
    for o in needed:
        outlook_map[o.company] = o
    report.outlooks = [outlook_map[s.company] for s in report.scores if s.company in outlook_map]

    return report

class Synthesizer:
    async def run(self, state_id: str, state: AgentState) -> tuple[AgentState, dict[str, Any]]: 
        state.state = "Synthesizing Report"
        SYSTEM = f"""
                You are a financial analysis engine that produces structured analysis and create a thorough news report as per given instructions.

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
                - Be concise and analytical; avoid hedging.
                - Output MUST be valid JSON conforming EXACTLY to the provided schema keys only.
                - Do NOT include explanations, markdown, or natural language commentary.
                - Scores must be integers 0–100 and the 'scores' array MUST be sorted by score descending.
                - Provide at most 3 rationale items per company; each under ~40 words.
                - For each rationale.supports, include JSON-path-like references into the input (e.g., "financials.gross_margin_quarterly.change_bps", "events[0].date").
                - Use period labels QoQ/YoY and 'bps' for margins consistently.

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
        normalized_report = _normalize_report(report)
        final_report = asdict(normalized_report)
        # print("Generated structured report:", final_report)
        outlook_map = {
            o["company"]: o["outlook"]
            for o in final_report["outlooks"]
        }

        # ctx = state.conversation_context
        # for score in final_report["scores"]:
        #     company = score["company"]
            # ctx["analyst_judgements"][company] = {
            #     "score": score["score"],
            #     "outlook": outlook_map.get(company),
            #     "rationale": score["rationale"]
            # }
        await save_report(state_id, final_report)
        # await save_state(state_id, state)
        return state, final_report
