from openai import OpenAI
import os
import logging

logger = logging.getLogger(__name__)
logger.info("Initializing OpenAI client")

client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
)
logger.info("OpenAI client initialized successfully")

def chat(system: str, user: str, tools=None, structured_output=None):
    logger.info("Creating chat completion")
    logger.info(f"System prompt: {system[:50]}...")  # Log first 50 chars of system prompt
    logger.info(f"User message: {user[:50]}...")  # Log first 50 chars of user message
    
    response = client.chat.completions.create(
        model="gemini-3-flash-preview",
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        tools=tools,
        response_format=structured_output
    )
    
    logger.info("Chat completion created successfully")
    return response
