"""Local chat model adapters."""

import json
from contextlib import closing
from http.client import HTTPConnection, HTTPException


DEFAULT_MODEL = "qwen3:1.7b"
OLLAMA_DOWNLOAD = "https://ollama.com/download/windows"
SYSTEM_MESSAGE = {
    "role": "system",
    "content": "You are a helpful general-purpose assistant. Reply in the user's language unless asked otherwise.",
}


class ModelError(Exception):
    pass


class OllamaUnavailable(ModelError):
    pass


class OllamaAdapter:
    def __init__(self, name):
        self.name = name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"

    @property
    def setup_message(self):
        return f"Run ollama pull {self.name} in PowerShell, then reload this page."

    def status(self):
        try:
            response = self._request("GET", "/api/tags", timeout=3)
            names = {model["name"] for model in response["models"]}
        except OllamaUnavailable:
            return {
                "ready": False,
                "message": f"Start Ollama for Windows. {self.setup_message}",
                "download": OLLAMA_DOWNLOAD,
            }
        except (ModelError, KeyError, TypeError):
            return {"ready": False, "message": "Restart Ollama, then reload this page."}

        if self.name not in names:
            return {
                "ready": False,
                "message": f"The model {self.name} is missing. {self.setup_message}",
            }
        return {"ready": True, "message": f"Running locally with {self.name}"}

    def reply(self, messages):
        response = self._request(
            "POST",
            "/api/chat",
            {
                "model": self.name,
                "messages": [SYSTEM_MESSAGE, *messages],
                "stream": False,
            },
            timeout=180,
        )
        try:
            reply = response["message"]["content"].strip()
        except (AttributeError, KeyError, TypeError) as exc:
            raise ModelError("Ollama returned an invalid reply.") from exc
        if not reply:
            raise ModelError("Ollama returned an empty reply. Try sending your message again.")
        return reply

    def _request(self, method, path, payload=None, *, timeout):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        try:
            with closing(HTTPConnection("127.0.0.1", 11434, timeout=timeout)) as connection:
                connection.request(method, path, body=body, headers=headers)
                response = connection.getresponse()
                if method == "POST" and response.status == 404:
                    raise ModelError(f"The model {self.name} is missing. {self.setup_message}")
                if response.status != 200:
                    raise ModelError(f"Ollama returned HTTP {response.status}. Check Ollama and try again.")
                return json.loads(response.read())
        except ConnectionError as exc:
            raise OllamaUnavailable("Ollama is unavailable. Start Ollama and try again.") from exc
        except TimeoutError as exc:
            if method == "GET":
                raise OllamaUnavailable("Ollama did not respond.") from exc
            raise ModelError("Ollama took too long to reply. Try sending your message again.") from exc
        except (HTTPException, OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ModelError("Could not read Ollama's response. Check Ollama and try again.") from exc


class MockAdapter:
    def status(self):
        return {"ready": True, "message": "Mock mode. Replies are simulated."}

    def reply(self, messages):
        return f"Mock reply: {messages[-1]['content']}"
