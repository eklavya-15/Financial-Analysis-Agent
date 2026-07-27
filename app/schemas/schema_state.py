from dataclasses import dataclass, field
from typing import List, Dict, Any
from app.schemas.schema_report import ReportSchema

@dataclass
class AgentState:
    state: str
    task: str
    companies: List[str] = field(default_factory=list)
    ticker: List[str] = field(default_factory=list)

    # Quantitative
    financial_metrics: Dict[str, Any] = field(default_factory=dict)

    # Qualitative
    news_events: List[Dict[str, Any]] = field(default_factory=list)

    # Drafting
    draft_report: ReportSchema | None = None

   # Conversation context for LLM
    conversation_context: Dict[str, Any] = field(default_factory=dict)

   # Conversation Memory
    conversation_memory: str = ""


    


