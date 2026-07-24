import os
import requests
from dotenv import load_dotenv

load_dotenv()

USER_KEY = os.getenv("PUSHOVER_USER")
APP_TOKEN = os.getenv("PUSHOVER_TOKEN")

def notify(title: str, message: str):
    requests.post(
        "https://api.pushover.net/1/messages.json",
        data={
            "token": APP_TOKEN,
            "user": USER_KEY,
            "title": title,
            "message": message,
        },
        timeout=10,
    )