import json
import os
import urllib.request
import urllib.error

from dotenv import load_dotenv

load_dotenv()

LLM_BASE_URL = os.getenv("LLM_BASE_URL")
LLM_MODEL = os.getenv("LLM_MODEL")
LLM_API_KEY = os.getenv("LLM_API_KEY")


def chat(messages, tools=None, tool_choice="auto", return_usage=False):
    if not LLM_BASE_URL or not LLM_MODEL or not LLM_API_KEY:
        raise RuntimeError("Не заданы настройки LLM в файле .env")

    url = f"{LLM_BASE_URL.rstrip('/')}/chat/completions"

    body = {
        "model": LLM_MODEL,
        "stream": False,
        "messages": messages
    }

    if tools:
        body["tools"] = tools
        body["tool_choice"] = tool_choice

    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {LLM_API_KEY}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))

        message = result["choices"][0]["message"]

        if return_usage:
            usage = result.get("usage", {})

            return {
                "message": message,
                "usage": {
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0)
                }
            }

        return message

    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Ошибка API: HTTP {error.code}. {details}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Не удалось подключиться к LLM: {error.reason}"
        ) from error
