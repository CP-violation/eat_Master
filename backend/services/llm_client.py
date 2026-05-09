import json
import urllib.request
from typing import TypeVar

from pydantic import BaseModel

from backend.config import settings


T = TypeVar("T", bound=BaseModel)


def call_ollama_json(prompt: str, output_model: type[T], temperature: float = 0.0) -> T:
    payload = {
        "model": settings.llm_model_name,
        "prompt": prompt,
        "stream": False,
        "format": output_model.model_json_schema(),
        "options": {
            "temperature": temperature,
        },
    }

    request = urllib.request.Request(
        url=settings.ollama_base_url.rstrip("/") + "/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=settings.ollama_timeout) as response:
        data = json.loads(response.read().decode("utf-8"))

    return output_model.model_validate_json(data["response"])
