from dataclasses import dataclass, field
from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)

@dataclass
class AgentState:
    state: str
    task: str
    companies: List[str] = field(default_factory=list)
    ticker: List[str] = field(default_factory=list)

    # Quantitative
    financial_metrics: Dict[str, Any] = field(default_factory=dict)

    # Qualitative
    news_sentiment: List[Dict[str, Any]] = field(default_factory=list)

    # Drafting
    draft_report: str = ""

    # Control
    revision_count: int = 0
    human_approved: bool = False

