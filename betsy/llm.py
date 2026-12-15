"""Betsy's connection to the LLM through the Fontys ICT AI gateway (Portkey).

If the AI service is unavailable, ask() returns an empty string instead of crashing,
so Betsy can fall back to simple rules and escalate to the manager.
"""
import os

from dotenv import load_dotenv
from portkey_ai import Portkey

load_dotenv()

client = Portkey(api_key=os.getenv("PORTKEY_API_KEY"))
MODEL = os.getenv("BETSY_MODEL")

PERSONA = """You are Betsy, the friendly purchasing assistant of Readers Haven, a small online bookstore
in Eindhoven run by its founder, Favour. You talk like a helpful colleague: warm, positive and clear,
but short and to the point. You never sound robotic or alarming, even when something goes wrong.
"""

def ask(system_prompt, user_prompt):
    """Send one question to the model and return its answer as text ('' if the AI is unavailable)."""
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": PERSONA + "\n" + system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content
    except Exception as error:                       # gateway down, blocked, timeout, ...
        print(f"  [AI unavailable: {str(error)[:120]}]")
        return ""


if __name__ == "__main__":
    answer = ask("You are Betsy, a purchasing assistant for an online bookstore.",
                 "Say hello in one sentence.")
    print(answer or "No answer: the AI service is unavailable.")