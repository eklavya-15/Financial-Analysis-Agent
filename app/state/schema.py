from typing import TypedDict, List, Dict, Any
import logging

logger = logging.getLogger(__name__)

class AgentState(TypedDict):
    task: str
    companies: List[str] = []
    ticker: List[str] = []

    # Quantitative
    financial_metrics: Dict[str, Any] = {}

    # Qualitative
    news_sentiment: List[Dict[str,str]] = []

    # Drafting
    draft_report: str = ""

    # Control
    revision_count: int = 0
    human_approved: bool = False

