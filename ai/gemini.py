"""Small Gemini client. The key travels in a header, never in the address, so it can't end up in logs."""
from __future__ import annotations

import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://generativelanguage.googleapis.com/v1beta/models"
FAST = "gemini-3.5-flash-lite"  # first try: quick and cheap
STRONG = "gemini-3.8-flash"  # only when the first answer doesn't pass the checks


class GeminiError(RuntimeError):
    """The message is safe to show to people."""


class Gemini:
    def __init__(self, key: str, timeout: float = 30, retries: int = 1):
        self.key, self.timeout, self.retries = key, timeout, retries

    def json(self, model: str, system: str, message: str, schema: dict) -> dict:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": message}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "responseSchema": schema},
        }
        request = Request(f"{API}/{model}:generateContent", data=json.dumps(body).encode(),
                          headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as reply:
                    data = json.load(reply)
                parts = data["candidates"][0]["content"]["parts"]
                return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
            except HTTPError as error:
                if error.code in (500, 503) and attempt < self.retries:
                    time.sleep(2 * 2 ** attempt)
                    continue
                raise GeminiError({429: "The free AI limit is used up for now. Try again later, or use the ready-made questions.",
                                   400: "Gemini didn't accept the request.", 401: "The Gemini key was refused.",
                                   403: "The Gemini key was refused.", 404: f"The model {model} isn't available."}
                                  .get(error.code, f"Gemini returned an error ({error.code}).")) from None
            except (URLError, TimeoutError):
                if attempt < self.retries:
                    continue
                raise GeminiError("Gemini couldn't be reached. Try again in a minute.") from None
            except (KeyError, IndexError, ValueError):
                raise GeminiError("Gemini sent back an answer the app couldn't read.") from None
