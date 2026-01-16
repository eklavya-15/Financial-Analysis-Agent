from app.utils.llm import chat
from pydantic import BaseModel
from typing import List
import json
import logging

class Route_response(BaseModel):
    agents: List[str]
    companies: List[str]


SYSTEM_PROMPT = """
You are a task router.
Given a user query, decide which agents are required and List all the involved companies
Return a JSON string with possible values:
["quant", "news"]
"""

def route(task:str) -> list[str]:
    logger = logging.getLogger(__name__)
    logger.info("Routing task to appropriate agents")
    logger.info(f"Task: {task}")
    response = chat(SYSTEM_PROMPT,task,structured_output=Route_response)
    logger.info("Received response from LLM")
    agents = json.loads(response.choices[0].message.content)
    logger.info(f"Agents to execute: {agents}")
    return agents

# Example: ["quant", "news"]