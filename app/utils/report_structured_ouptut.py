import json
from app.utils.llm import chat
from app.state.schema_report import ReportSchema

async def generate_structured_report(system, payload, retries=2):
    last_error = None

    for attempt in range(retries + 1):
        print(f"Attempt {attempt + 1} to generate structured report...")
        resp = await chat(system, payload)
        raw = resp.choices[0].message.content.strip()

        try:
            data = json.loads(raw)
            return ReportSchema(**data)   # ✅ dataclass hydration
        except (json.JSONDecodeError, TypeError) as e:
            last_error = str(e)
            system += f"\nInvalid output:\n{e}\nFix it."

    raise RuntimeError(f"Failed structured output:\n{last_error}")
