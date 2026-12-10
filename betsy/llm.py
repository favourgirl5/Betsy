"""Betsy's connection to the LLM through the Fontys ICT AI gateway."""
import os

from dotenv import load_dotenv
from portkey_ai import Portkey

load_dotenv()

client = Portkey(api_key=os.getenv("PORTKEY_API_KEY"))
MODEL = os.getenv("BETSY_MODEL")


def ask(system_prompt, user_prompt):
    """Send one question to the model and return its answer as text."""
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return response.choices[0].message.content


if __name__ == "__main__":
    print(ask("You are Betsy, a purchasing assistant for an online bookstore.",
              "Say hello in one sentence."))