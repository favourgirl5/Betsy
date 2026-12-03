"""Betsy's gateway to SharePoint."""
import os

import requests
from dotenv import load_dotenv

load_dotenv()

GETDATA_URL = os.getenv("BETSY_GETDATA_URL")
TIMEOUT_SECONDS = 60


def get_data():
    """Fetch all books and sales from SharePoint via the Betsy_getdata flow."""
    if not GETDATA_URL:
        raise RuntimeError("BETSY_GETDATA_URL is missing in .env")

    response = requests.get(GETDATA_URL, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()  # stop with a clear error if the flow failed
    data = response.json()
    return data["books"], data["sales"]


if __name__ == "__main__":
    books, sales = get_data()
    print(f"{len(books)} books, {len(sales)} sales rows")
    print("First book:", books[0])
    print("First sale:", sales[0])