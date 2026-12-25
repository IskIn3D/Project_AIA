from agent import agent as agent_module


def test_trace_records_llm_requests_and_iteration_limit(monkeypatch):
    metrics = {}
    chat_calls = []

    def fake_chat(messages, **kwargs):
        chat_calls.append(messages)

        message = {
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

        if kwargs.get("return_usage"):
            return {
                "message": message,
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15
                }
            }

        return message
    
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

    agent_module.run_agent(
        "Выполни тестовый запрос",
        history,
        metrics
    )

    trace = metrics["trace"]
    event_types = [event["type"] for event in trace]

    assert event_types.count("llm_request") == agent_module.MAX_ITERATIONS
    assert event_types.count("llm_response") == agent_module.MAX_ITERATIONS
    assert event_types.count("tool_call") == agent_module.MAX_ITERATIONS
    assert event_types.count("tool_result") == agent_module.MAX_ITERATIONS

    assert "iteration_limit" in event_types

    assert all("step" in event for event in trace)
    assert [event["step"] for event in trace] == list(
        range(1, len(trace) + 1)
    )

def test_trace_records_deterministic_refund_request(monkeypatch):
    metrics = {}
    tool_calls = []

    def fake_execute_tool(name, arguments):
        tool_calls.append(name)

        return {
            "eligible": True,
            "reason": "Курс ещё не начался",
            "amount": 7920
        }

    monkeypatch.setattr(
        agent_module,
        "execute_tool",
        fake_execute_tool
    )

    history = [
        {
            "role": "system",
            "content": "Тестовая системная инструкция"
        }
    ]

    pending_refund = {}

    answer = agent_module.run_agent(
        "Оформить возврат заказа A-107, email: anna.belova@example.com",
        history,
        metrics,
        pending_refund=pending_refund
    )

    trace = metrics["trace"]
    event_types = [event["type"] for event in trace]

    assert answer
    assert "Подтверждаете оформление возврата?" in answer

    assert tool_calls == ["check_refund_eligibility"]

    assert "tool_call" in event_types
    assert "tool_result" in event_types
    assert "final_answer" in event_types

    assert pending_refund["order_id"] == "A-107"

    tool_result = next(
        event for event in trace
        if event["type"] == "tool_result"
    )

    assert tool_result["result"]["eligible"] is True
    assert tool_result["result"]["amount"] == 7920
