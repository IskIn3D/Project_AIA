
import json
import urllib.request

from agent.llm import LLM_BASE_URL, LLM_MODEL, LLM_API_KEY


tools = [
    {
        "type": "function",
        "function": {
            "name": "get_order_for_customer",
            "description": "Находит заказ конкретного покупателя по email и номеру заказа.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {
                        "type": "string",
                        "description": "Email покупателя"
                    },
                    "order_id": {
                        "type": "string",
                        "description": "Номер заказа"
                    }
                },
                "required": ["email", "order_id"],
                "additionalProperties": False
            }
        }
    }
]


body = {
    "model": LLM_MODEL,
    "stream": False,
    "messages": [
        {
            "role": "user",
            "content": (
                "Найди заказ A-105 покупателя "
                "anna.belova@example.com. "
                "Используй инструмент get_order_for_customer."
            )
        }
    ],
    "tools": tools,
    "tool_choice": "auto"
}


request = urllib.request.Request(
    f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
    data=json.dumps(body).encode("utf-8"),
    headers={
        "Authorization": f"Bearer {LLM_API_KEY}",
        "Content-Type": "application/json"
    },
    method="POST"
)


with urllib.request.urlopen(request, timeout=120) as response:
    result = json.loads(response.read().decode("utf-8"))


message = result["choices"][0]["message"]

print("Ответ модели:")
print(json.dumps(message, ensure_ascii=False, indent=2))
