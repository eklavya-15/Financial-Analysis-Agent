import os, asyncio
from openai import OpenAI
from dotenv import load_dotenv
os.environ["TOGETHER_NO_BANNER"] = "1"
from together import Together

load_dotenv()

# Hide Together SDK banner

# client = OpenAI(
#  base_url="https://openrouter.ai/api/v1",
#  api_key=os.getenv("OPENROUTER_API_KEY")
# )

client = Together()

# client = OpenAI(
#     api_key=os.getenv("GEMINI_API_KEY"),
#     base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
# )

# client = OpenAI(
#     api_key=os.getenv("OPENAI_API_KEY")
# )


MODEL_OPTIONS=["mistralai/devstral-2512:free", "gemini-3-flash-preview","openai/gpt-oss-120b","moonshotai/Kimi-K2-Thinking"]
MODEL=MODEL_OPTIONS[2]

async def chat(system: str, user: str, tools=None, structured_output=None):
    
    def _call():
        if structured_output:
            return client.chat.completions.parse(
                model=MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                tools=tools if tools else [],
                response_format=structured_output
            )
        else:
            return client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                tools=tools if tools else []
            )
    
    return await asyncio.to_thread(_call)
