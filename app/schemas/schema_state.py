from dataclasses import dataclass, field
from typing import List, Dict, Any
from app.schemas.schema_conversation_context import ConversationContext
from app.schemas.schema_report import ReportSchema

@dataclass
class AgentState:
    state: str
    task: str
    companies: List[str] = field(default_factory=list)
    ticker: List[str] = field(default_factory=list)

    # Quantitative
    financial_metrics: Dict[str, Any] = field(default_factory=dict)
    ai_financial_highlights: str = field(default_factory=str)
    
    # Qualitative
    news_events: List[Dict[str, Any]] = field(default_factory=list)
    ai_news_insights: List[Dict[str, Any]] = field(default_factory=list)
    
   # Conversation context for LLM
    # conversation_context: ConversationContext = field(default_factory=ConversationContext)

   # Conversation History
    conversation_history: List[Dict[str, str]] = field(default_factory=list)


    


