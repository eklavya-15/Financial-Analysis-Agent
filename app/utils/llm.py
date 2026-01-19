from openai import OpenAI
from dotenv import load_dotenv
import os

load_dotenv()

client = OpenAI(
 base_url="https://openrouter.ai/api/v1",
 api_key=os.getenv("OPENROUTER_API_KEY")
)

MODEL="mistralai/devstral-2512:free"

async def chat(system: str, user: str, tools=None, structured_output=None):

    if structured_output:
        response = client.chat.completions.parse(
            model=MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            tools=tools if tools else [],
            response_format=structured_output
        )
    else:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            tools=tools if tools else []
        )

    return response
