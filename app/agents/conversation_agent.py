from app.state.persist_state import get_persist_state_disk, save_persist_state_disk
from app.utils.llm import chat
import json
import asyncio

SYSTEM = """
You are a financial analysis assistant.

Rules:
- Use ONLY the provided context.
- Treat context as immutable facts.
- Use memory only to maintain conversational continuity.
- Do NOT invent numbers, events, or news.
- If the question requires new data, explicitly say so.
- Be precise and analytical, not verbose.
"""

class ConversationAgent:
    async def run(self, state_id: str, user_question: str) -> str:
        state = await get_persist_state_disk(state_id)

        payload = {
            "context": state.get("conversation_context", {}),
            "memory": state.get("conversation_memory", ""),
            "question": user_question
        }

        resp = await chat(SYSTEM, json.dumps(payload))
        answer = resp.choices[0].message.content.strip()

        # Update rolling memory (lightweight, bounded)
        state["conversation_memory"] = self._update_memory(
            state.get("conversation_memory", ""),
            user_question,
            answer
        )

        # Return answer first, then persist state (fire-and-forget)
        asyncio.create_task(save_persist_state_disk(state_id, state))
        return answer

    def _update_memory(self, memory: str, question: str, answer: str) -> str:
        """
        Keep a compact rolling summary instead of full chat history.
        """
        new_entry = f"""
            User asked: {question}
            Assistant answered: {answer}
        """
        updated = (memory + new_entry).strip()

        # Hard limit memory size (prevents token bloat)
        MAX_CHARS = 1200
        if len(updated) > MAX_CHARS:
            updated = updated[-MAX_CHARS:]

        return updated
