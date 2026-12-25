from agent import agent as agent_module


def test_agent_stops_after_max_iterations(monkeypatch):
    chat_calls = []

    def fake_chat(messages, **kwargs):
        chat_calls.append(messages)

        return {
            "content": None,
            "tool_calls": [
                {
                    "id": f"test_call_{len(chat_calls)}",
                    "type": "function",
                    "function": {
                        "name": "get_customer_orders",
                        "arguments": "{}"
                    }
                }
            ]
        }

    def fake_execute_tool(name, arguments):
        return {"success": True}

    monkeypatch.setattr(agent_module, "chat", fake_chat)
    monkeypatch.setattr(agent_module, "execute_tool", fake_execute_tool)

    history = [
        {
            "role": "system",
            "content": "Тестовая системная инструкция"
        }
    ]

    answer = agent_module.run_agent(
        "Выполни тестовый запрос",
        history
    )

    assert len(chat_calls) == agent_module.MAX_ITERATIONS
    assert len(chat_calls) == 5

    assert (
        "Не удалось завершить обработку запроса"
        in answer
    )

    assert history[-1]["role"] == "assistant"
    assert history[-1]["content"] == answer
