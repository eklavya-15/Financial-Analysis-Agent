
import os
from typing import Optional
from dotenv import load_dotenv
from openai import AsyncOpenAI, APIStatusError
from openai.types.chat import ChatCompletionMessageParam

load_dotenv()

# Provider configuration
_DEFAULT_PROVIDER = "meta"
_PROVIDER: Optional[str] = None

MODEL_MAP = {
    "openai": "gpt-5",
    "together": "openai/gpt-oss-120b",
    "openrouter": "openai/gpt-oss-120b",
    "gemini": "gemini-3-flash-preview",
    "meta": "muse-ember-1.0",
}

PROVIDER_CONFIG = {
    "openai": {
        "api_key": "OPENAI_API_KEY",
        "base_url": "https://api.openai.com/v1",
    },
    "together": {
        "api_key": "TOGETHER_API_KEY",
        "base_url": "https://api.together.ai/v1",
    },
    "openrouter": {
        "api_key": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1",
    },
    "gemini": {
        "api_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
    },
    "meta": {
        "api_key": "META_API_KEY",
        "base_url": "https://api.meta.ai/v1",
    },
}


def set_provider(provider: str):
    global _PROVIDER

    provider = provider.lower()

    if provider not in PROVIDER_CONFIG:
        raise ValueError(f"Unknown provider: {provider}")

    _PROVIDER = provider


def get_provider() -> str:
    if _PROVIDER:
        return _PROVIDER

    return os.getenv("LLM_PROVIDER", _DEFAULT_PROVIDER).lower()


def get_client(provider: str) -> AsyncOpenAI:
    provider = provider.lower()

    if provider not in PROVIDER_CONFIG:
        raise ValueError(f"Unknown provider: {provider}")

    config = PROVIDER_CONFIG[provider]
    api_key = os.getenv(config["api_key"])

    if not api_key:
        raise ValueError(f"Missing API key: {config['api_key']}")

    return AsyncOpenAI(
        api_key=api_key,
        base_url=config["base_url"],
    )


# Chat API (single entry)
async def chat(
    system: str,
    *,
    user_query: Optional[str] = None,
    conversation_history: Optional[list[ChatCompletionMessageParam]] = None,
    structured_output=None,
    payload=None,
):
    provider = get_provider()
    model = MODEL_MAP[provider]

    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": system}
    ]

    if conversation_history:
        messages.extend(conversation_history)

    if user_query:
        messages.append({
            "role": "user",
            "content": user_query,
        })

    kwargs = {}

    if structured_output is not None:
        kwargs["response_format"] = structured_output

    async with get_client(provider) as client:
        print("Provider:", provider)
        print("Base URL:", client.base_url)
        print("Model:", model)

        try:
            return await client.chat.completions.create(
                model=model,
                messages=messages,
                **kwargs,
            )

        except APIStatusError as e:
            print("Request URL:", e.request.url)
            print("Status code:", e.status_code)
            print("Error:", e.body)
            raise
