import os
import requests
from dotenv import load_dotenv

load_dotenv()

def notify(title: str, message: str) -> bool:
    try:
        response = requests.post(
            "https://api.pushover.net/1/messages.json",
            data={
                "token": os.getenv("PUSHOVER_TOKEN"),
                "user": os.getenv("PUSHOVER_USER"),
                "title": title,
                "message": message,
            },
            timeout=5,
        )

        response.raise_for_status()
        return True

    except requests.exceptions.RequestException as exc:
        # logger.warning("Pushover notification failed: %s", exc)
        return False