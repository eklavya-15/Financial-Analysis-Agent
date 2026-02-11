import os
import asyncio
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

# -------------------------
# Provider configuration
# -------------------------

_DEFAULT_PROVIDER = "openai"
_PROVIDER = None  # runtime override


def set_provider(provider: str):
    """
    Set provider globally at runtime.
    Example: set_provider("together")
    """
    global _PROVIDER
    _PROVIDER = provider.lower()


def get_provider() -> str:
    """
    Resolve provider from:
    1. Runtime override
    2. Environment variable
    3. Default
    """
    if _PROVIDER:
        return _PROVIDER

    return os.getenv("LLM_PROVIDER", _DEFAULT_PROVIDER).lower()


# -------------------------
# Client factory (LAZY)
# -------------------------

def get_client(provider: str):
    provider = provider.lower()

    if provider == "together":
        try:
            os.environ["TOGETHER_NO_BANNER"] = "1"
            from together import Together
            return Together(api_key=os.getenv("TOGETHER_API_KEY"))
        except ImportError:
            raise RuntimeError(
                "Together SDK not installed. "
                "Install locally with: pip install together"
            )

    if provider == "openai":
        from openai import OpenAI
        return OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    if provider == "openrouter":
        from openai import OpenAI
        return OpenAI(
            api_key=os.getenv("OPENROUTER_API_KEY"),
            base_url="https://openrouter.ai/api/v1"
        )

    if provider == "gemini":
        from openai import OpenAI
        return OpenAI(
            api_key=os.getenv("GEMINI_API_KEY"),
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
        )

    raise ValueError(f"Unknown provider: {provider}")


# -------------------------
# Model mapping
# -------------------------

MODEL_MAP = {
    "openai": "gpt-4o-mini",
    "together": "openai/gpt-oss-120b",
    "openrouter": "openai/gpt-oss-120b",
    "gemini": "gemini-3-flash-preview",
}


# -------------------------
# Chat API (single entry)
# -------------------------

async def chat(
    system: str,
    user: str,
    *,
    tools: Optional[list] = None,
    structured_output=None,
):
    provider = get_provider()
    client = get_client(provider)
    model = MODEL_MAP[provider]

    def _call():
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        if structured_output:
            return client.chat.completions.parse(
                model=model,
                messages=messages,
                tools=tools or [],
                response_format=structured_output,
            )

        return client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools or [],
        )

    return await asyncio.to_thread(_call)
