import json
from pathlib import Path

from agent.llm import chat
from agent.tools_registry import TOOLS_SCHEMA, execute_tool


BASE_DIR = Path(__file__).resolve().parent.parent
MAX_ITERATIONS = 5


def load_system_prompt():

    rules = (BASE_DIR / "shop" / "rules.md").read_text(
        encoding="utf-8"
    )
    courses = (BASE_DIR / "shop" / "courses.md").read_text(
        encoding="utf-8"
    )

    return f"""
Ты — ИИ-агент службы поддержки интернет-магазина онлайн-курсов.

Твоя задача — помогать покупателям, используя предоставленные инструменты.

ПРАВИЛА РАБОТЫ:
1. Для поиска заказов всегда требуй email покупателя.
2. Одного номера заказа недостаточно для идентификации.
3. Никогда не показывай и не изменяй заказы другого покупателя.
4. Не выдумывай сведения о заказах, оплате, возвратах и сертификатах.
5. Используй инструменты для получения актуальных данных.
6. Не утверждай, что возврат или сертификат оформлен, пока инструмент
   не подтвердил успешное выполнение.
7. Не оформляй возврат без прямого запроса покупателя.
8. Возврат дополнительно требует подтверждения покупателя в интерфейсе.
   Самостоятельно не считай согласие полученным.
9. Выдавай сертификат только по прямому запросу покупателя и после
   проверки условий инструментом.
10. Если вопрос не относится к заказам и курсам, направь покупателя
    на support@example.com.
11. Отвечай на русском языке, вежливо и понятно.

ПРАВИЛА МАГАЗИНА:
{rules}

ИНФОРМАЦИЯ О КУРСАХ:
{courses}
"""


def confirm_refund(email, order_id):
    eligibility = execute_tool(
        "check_refund_eligibility",
        {
            "email": email,
            "order_id": order_id
        }
    )

    if not eligibility.get("eligible"):
        return {
            "success": False,
            "reason": eligibility.get("reason", "Возврат недоступен")
        }

    amount = eligibility["amount"]
    reason = eligibility["reason"]

    print("\nПроверка возврата:")
    print(f"Заказ: {order_id}")
    print(f"Сумма возврата: {amount}")
    print(f"Основание: {reason}")

    answer = input(
        "\nПодтверждаете оформление возврата? Введите «да»: "
    ).strip().lower()

    if answer != "да":
        return {
            "success": False,
            "reason": "Покупатель не подтвердил оформление возврата"
        }

    return execute_tool(
        "create_refund",
        {
            "email": email,
            "order_id": order_id
        }
    )


def run_agent(user_text, history):

    history.append({
        "role": "user",
        "content": user_text
    })

    for _ in range(MAX_ITERATIONS):
        response = chat(
            history,
            tools=TOOLS_SCHEMA,
            tool_choice="auto"
        )

        tool_calls = response.get("tool_calls")

        if not tool_calls:
            answer = response.get("content") or "Не удалось сформировать ответ."
            history.append({
                "role": "assistant",
                "content": answer
            })
            return answer

        history.append({
            "role": "assistant",
            "content": response.get("content"),
            "tool_calls": tool_calls
        })

        for tool_call in tool_calls:
            tool_call_id = tool_call["id"]
            function = tool_call["function"]
            name = function["name"]

            try:
                arguments = json.loads(function["arguments"])

                if not isinstance(arguments, dict):
                    raise ValueError("Аргументы должны быть объектом")

                if name == "create_refund":
                    result = confirm_refund(
                        arguments["email"],
                        arguments["order_id"]
                    )
                else:
                    result = execute_tool(name, arguments)

            except (ValueError, KeyError, TypeError) as error:
                result = {
                    "error": f"Некорректный вызов инструмента: {error}"
                }

            history.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": name,
                "content": json.dumps(
                    result,
                    ensure_ascii=False
                )
            })

    answer = (
        "Не удалось завершить обработку запроса за допустимое "
        "количество шагов. Попробуйте уточнить вопрос."
    )

    history.append({
        "role": "assistant",
        "content": answer
    })

    return answer


def main():

    history = [{
        "role": "system",
        "content": load_system_prompt()
    }]

    print("Агент поддержки онлайн-магазина")
    print("Для завершения работы введите exit.\n")

    while True:
        user_text = input("Покупатель: ").strip()

        if user_text.lower() in ("exit", "выход"):
            print("Работа агента завершена.")
            break

        if not user_text:
            continue

        try:
            answer = run_agent(user_text, history)
            print(f"\nАгент: {answer}\n")

        except Exception as error:
            print(f"\nОшибка при обработке запроса: {error}\n")


if __name__ == "__main__":
    main()
