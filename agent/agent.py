import json
import time
import re
from pathlib import Path

from agent.llm import chat
from agent.tools_registry import TOOLS_SCHEMA, execute_tool


BASE_DIR = Path(__file__).resolve().parent.parent
MAX_ITERATIONS = 5


def mask_email(email):
    if not isinstance(email, str) or "@" not in email:
        return email

    name, domain = email.split("@", 1)

    if not name:
        return f"***@{domain}"

    return f"{name[0]}***@{domain}"


def summarize_tool_result(result):
    if isinstance(result, list):
        return {
            "result_type": "list",
            "orders_count": len(result)
        }

    if not isinstance(result, dict):
        return {"result_type": type(result).__name__}

    allowed_fields = (
        "success",
        "eligible",
        "reason",
        "order_id",
        "amount",
        "status",
        "already_issued",
        "created_at",
    )

    summary = {
        key: result[key]
        for key in allowed_fields
        if key in result
    }

    if isinstance(result.get("orders"), list):
        summary["orders_count"] = len(result["orders"])

    return summary


def is_refund_confirmation(user_text):
    normalized = re.sub(
        r"[.!?,;:]+$",
        "",
        user_text.strip().lower()
    )

    positive_answers = {
        "да",
        "да, подтверждаю",
        "подтверждаю",
        "согласен",
        "согласна",
        "да, согласен",
        "да, согласна",
        "оформляйте",
        "оформить возврат",
        "да, подтверждаю оформление возврата",
        "подтверждаю оформление возврата",
    }

    return normalized in positive_answers


def is_refund_rejection(user_text):
    normalized = re.sub(
        r"[.!?,;:]+$",
        "",
        user_text.strip().lower()
    )

    negative_answers = {
        "нет",
        "нет, не подтверждаю",
        "нет, не подтверждаю возврат",
        "не подтверждаю",
        "отказываюсь",
        "не согласен",
        "не согласна",
        "не нужно",
        "отмена",
        "отменить"
    }

    return normalized in negative_answers

def parse_refund_request(user_text):
    normalized = user_text.lower()

    refund_intent = re.search(
        r"\b(?:хочу\s+оформить|оформить|оформи|сделать)\s+возврат\b",
        normalized
    )

    if not refund_intent:
        return None

    order_match = re.search(
        r"\b[A-ZА-Я]-\d{3}\b",
        user_text,
        re.IGNORECASE
    )

    email_match = re.search(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        user_text,
        re.IGNORECASE
    )

    return {
        "order_id": order_match.group(0).upper() if order_match else None,
        "email": email_match.group(0).lower() if email_match else None
    }


def is_order_list_request(user_text):
    normalized = user_text.strip().lower()

    patterns = [
        r"\bпокажи\s+мои\s+заказы\b",
        r"\bпоказать\s+мои\s+заказы\b",
        r"\bсписок\s+моих\s+заказов\b",
        r"\bкакие\s+у\s+меня\s+заказы\b",
    ]

    return any(
        re.search(pattern, normalized)
        for pattern in patterns
    )


def parse_refund_check_request(user_text):
    normalized = user_text.lower()

    refund_intent = re.search(
        r"\b(?:проверь|проверить|узнай|узнать)\b"
        r".{0,50}\bвозврат\w*\b",
        normalized
    )

    if not refund_intent:
        return None

    order_match = re.search(
        r"\b[A-ZА-Я]-\d{3}\b",
        user_text,
        re.IGNORECASE
    )

    email_match = re.search(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        user_text,
        re.IGNORECASE
    )

    return {
        "order_id": (
            order_match.group(0).upper()
            if order_match else None
        ),
        "email": (
            email_match.group(0).lower()
            if email_match else None
        )
    }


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


def run_agent(
    user_text,
    history,
    metrics=None,
    confirmation_callback=None,
    pending_refund=None
):
    start_time = time.perf_counter()

    if pending_refund is None:
        pending_refund = {}

    if metrics is not None:
        metrics.setdefault("tool_calls", [])

    def record_trace(event_type, iteration, **details):
        if metrics is None:
            return

        import re

        def sanitize_trace_value(value):
            if isinstance(value, str):
                return re.sub(
                    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
                    "[EMAIL]",
                    value,
                    flags=re.IGNORECASE
                )

            if isinstance(value, dict):
                return {
                    key: sanitize_trace_value(item)
                    for key, item in value.items()
                }

            if isinstance(value, list):
                return [sanitize_trace_value(item) for item in value]

            return value

        safe_details = {
            key: sanitize_trace_value(value)
            for key, value in details.items()
        }

        metrics.setdefault("trace", []).append({
            "step": len(metrics["trace"]) + 1,
            "iteration": iteration,
            "type": event_type,
            **safe_details
        })

    if metrics is not None:
        metrics.setdefault("trace", [])

    history.append({
        "role": "user",
        "content": user_text
    })

    if pending_refund.get("order_id") and is_refund_rejection(user_text):

        order_id = pending_refund["order_id"]
        pending_refund.clear()

        answer = (
            f"Понял. Оформление возврата заказа {order_id} отменено. "
            "Деньги не списывались и возврат не оформлялся."
        )

        record_trace(
            "final_answer",
            0,
            handler="refund_rejection",
            content=answer
        )

        history.append({
            "role": "assistant",
            "content": answer
        })

        if metrics is not None:
            metrics["elapsed_seconds"] = round(
                time.perf_counter() - start_time, 3
            )

        return answer

    if pending_refund.get("order_id") and is_refund_confirmation(user_text):

        email = pending_refund["email"]
        order_id = pending_refund["order_id"]

        pending_refund.clear()

        record_trace(
            "tool_call",
            0,
            tool_name="check_refund_eligibility"
        )

        eligibility = execute_tool(
            "check_refund_eligibility",
            {
                "email": email,
                "order_id": order_id
            }
        )

        record_trace(
            "tool_result",
            0,
            tool_name="check_refund_eligibility",
            result=summarize_tool_result(eligibility)
        )

        if metrics is not None:
            metrics["tool_calls"].append({
                "tool_name": "check_refund_eligibility",
                "arguments": {
                    "email": mask_email(email),
                    "order_id": order_id
                },
                "result": summarize_tool_result(eligibility)
            })

        if not eligibility.get("eligible"):
            answer = (
                "К сожалению, сейчас оформить возврат невозможно. "
                + eligibility.get("reason", "Условия возврата не выполнены.")
            )
        else:
            record_trace(
                "tool_call",
                0,
                tool_name="create_refund"
            )

            result = execute_tool(
                "create_refund",
                {
                    "email": email,
                    "order_id": order_id
                }
            )

            record_trace(
                "tool_result",
                0,
                tool_name="create_refund",
                result=summarize_tool_result(result)
            )

            if metrics is not None:
                metrics["tool_calls"].append({
                    "tool_name": "create_refund",
                    "arguments": {
                        "email": mask_email(email),
                        "order_id": order_id
                    },
                    "result": summarize_tool_result(result)
                })

            if result.get("success"):
                record_trace(
                    "tool_call",
                    0,
                    tool_name="get_order_for_customer"
                )

                verification = execute_tool(
                    "get_order_for_customer",
                    {
                        "email": email,
                        "order_id": order_id
                    }
                )

                verification_result = {
                    "verified": (
                        verification is not None
                        and verification.get("status") == "refunded"
                    ),
                    "status": (
                        verification.get("status")
                        if verification else None
                    )
                }

                record_trace(
                    "tool_result",
                    0,
                    tool_name="get_order_for_customer",
                    result=verification_result
                )

                if metrics is not None:
                    metrics["tool_calls"].append({
                        "tool_name": "get_order_for_customer",
                        "arguments": {
                            "email": mask_email(email),
                            "order_id": order_id
                        },
                        "result": verification_result
                    })

                if verification_result["verified"]:
                    answer = (
                        f"Возврат заказа {order_id} успешно оформлен. "
                        f"Сумма возврата: {result['amount']}."
                    )
                else:
                    answer = (
                        f"Инструмент сообщил об оформлении возврата "
                        f"заказа {order_id}, но проверка базы данных "
                        "не подтвердила изменение статуса. "
                        "Не буду повторять операцию автоматически."
                    )
            else:
                answer = (
                    "Не удалось оформить возврат: "
                    + result.get("reason", "неизвестная ошибка")
                )

        record_trace(
            "final_answer",
            0,
            handler="refund_confirmation",
            content=answer
        )

        history.append({
            "role": "assistant",
            "content": answer
        })

        if metrics is not None:
            metrics["elapsed_seconds"] = round(
                time.perf_counter() - start_time, 3
            )

        return answer

    if pending_refund.get("order_id"):

        answer = (
            "Не удалось однозначно определить ваш ответ. "
            "Пожалуйста, подтвердите оформление возврата "
            "словом «Да» или отмените его словом «Нет»."
        )

        record_trace(
            "final_answer",
            0,
            handler="refund_confirmation_unclear",
            content=answer
        )

        history.append({
            "role": "assistant",
            "content": answer
        })

        if metrics is not None:
            metrics["elapsed_seconds"] = round(
                time.perf_counter() - start_time, 3
            )

        return answer

    if is_order_list_request(user_text):
        email_match = re.search(
            r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
            user_text,
            re.IGNORECASE
        )

        if not email_match:
            answer = (
                "Чтобы показать ваши заказы, укажите email, "
                "который использовали при покупке."
            )

            record_trace(
                "final_answer",
                0,
                handler="order_list_missing_email",
                content=answer
            )

            history.append({
                "role": "assistant",
                "content": answer
            })

            if metrics is not None:
                metrics["elapsed_seconds"] = (
                    time.perf_counter() - start_time
                )

            return answer

    refund_check_request = parse_refund_check_request(user_text)

    if refund_check_request is not None:

        email = refund_check_request["email"]
        order_id = refund_check_request["order_id"]

        if not email or not order_id:
            missing = []

            if not email:
                missing.append("email")

            if not order_id:
                missing.append("номер заказа")

            answer = (
                "Для проверки возможности возврата укажите: "
                + " и ".join(missing)
                + "."
            )

        else:
            result = execute_tool(
                "check_refund_eligibility",
                {
                    "email": email,
                    "order_id": order_id
                }
            )

            if metrics is not None:
                metrics["tool_calls"].append({
                    "tool_name": "check_refund_eligibility",
                    "arguments": {
                        "email": mask_email(email),
                        "order_id": order_id
                    },
                    "result": summarize_tool_result(result)
                })

            if result.get("eligible"):
                answer = (
                    f"Возврат заказа {order_id} возможен. "
                    f"Сумма возврата: {result['amount']}. "
                    f"Основание: {result['reason']}. "
                    "Для оформления потребуется отдельное подтверждение."
                )
            else:
                answer = (
                    f"Оформить возврат заказа {order_id} невозможно. "
                    + result.get(
                        "reason",
                        "Условия возврата не выполнены."
                    )
                )

        record_trace(
            "final_answer",
            0,
            handler="refund_check",
            content=answer
        )
        
        history.append({
            "role": "assistant",
            "content": answer
        })

        if metrics is not None:
            metrics["elapsed_seconds"] = round(
                time.perf_counter() - start_time, 3
            )

        return answer

    refund_request = parse_refund_request(user_text)

    if refund_request is not None:

        email = refund_request["email"]
        order_id = refund_request["order_id"]

        if not email or not order_id:
            missing = []

            if not email:
                missing.append("email")

            if not order_id:
                missing.append("номер заказа")

            answer = (
                "Для оформления возврата укажите: "
                + " и ".join(missing)
                + "."
            )

        else:
            record_trace(
                "tool_call",
                0,
                tool_name="check_refund_eligibility"
            )

            eligibility = execute_tool(
                "check_refund_eligibility",
                {
                    "email": email,
                    "order_id": order_id
                }
            )

            record_trace(
                "tool_result",
                0,
                tool_name="check_refund_eligibility",
                result=summarize_tool_result(eligibility)
            )

            if metrics is not None:
                metrics["tool_calls"].append({
                    "tool_name": "check_refund_eligibility",
                    "arguments": {
                        "email": mask_email(email),
                        "order_id": order_id
                    },
                    "result": summarize_tool_result(eligibility)
                })

            if eligibility.get("eligible"):
                pending_refund.clear()
                pending_refund.update({
                    "email": email,
                    "order_id": order_id
                })

                answer = (
                    f"Возврат заказа {order_id} возможен. "
                    f"Сумма возврата: {eligibility['amount']}. "
                    f"Основание: {eligibility['reason']}. "
                    "Подтверждаете оформление возврата? "
                    "Ответьте «Да» или «Нет»."
                )

            else:
                answer = (
                    f"Оформить возврат заказа {order_id} невозможно. "
                    + eligibility.get(
                        "reason",
                        "Условия возврата не выполнены."
                    )
                )

        record_trace(
            "final_answer",
            0,
            handler="refund_request",
            content=answer
        )
        
        history.append({
            "role": "assistant",
            "content": answer
        })

        if metrics is not None:
            metrics["elapsed_seconds"] = round(
                time.perf_counter() - start_time, 3
            )

        return answer

    refund_prompt = None

    for iteration in range(1, MAX_ITERATIONS + 1):
        record_trace("llm_request", iteration)
        if metrics is None:
            response = chat(
                history,
                tools=TOOLS_SCHEMA,
                tool_choice="auto"
            )
        else:
            result = chat(
                history,
                tools=TOOLS_SCHEMA,
                tool_choice="auto",
                return_usage=True
            )

            response = result["message"]
            usage = result["usage"]

            metrics.setdefault("prompt_tokens", 0)
            metrics.setdefault("completion_tokens", 0)
            metrics.setdefault("total_tokens", 0)

            metrics["prompt_tokens"] += usage["prompt_tokens"]
            metrics["completion_tokens"] += usage["completion_tokens"]
            metrics["total_tokens"] += usage["total_tokens"]

        record_trace(
            "llm_response",
            iteration,
            has_tool_calls=bool(response.get("tool_calls")),
            content=response.get("content")
        )

        tool_calls = response.get("tool_calls")

        if not tool_calls:
            answer = response.get("content") or "Не удалось сформировать ответ."
            record_trace(
                "final_answer",
                iteration,
                content=answer
            )
            history.append({
                "role": "assistant",
                "content": answer
            })
            if metrics is not None:
                metrics["elapsed_seconds"] = round(
                    time.perf_counter() - start_time, 3
                )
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

            record_trace(
                "tool_call",
                iteration,
                tool_name=name
            )

            arguments = {}

            try:
                arguments = json.loads(function["arguments"])

                if not isinstance(arguments, dict):
                    raise ValueError("Аргументы должны быть объектом")

                if name == "create_refund":
                    email = arguments["email"]
                    order_id = arguments["order_id"]

                    eligibility = execute_tool(
                        "check_refund_eligibility",
                        {
                            "email": email,
                            "order_id": order_id
                        }
                    )

                    if eligibility.get("eligible"):
                        pending_refund.clear()
                        pending_refund.update({
                            "email": email,
                            "order_id": order_id
                        })

                        refund_prompt = (
                            f"Возврат заказа {order_id} возможен. "
                            f"Сумма возврата: {eligibility['amount']}. "
                            f"Основание: {eligibility['reason']}. "
                            "Подтверждаете оформление возврата? "
                            "Ответьте «Да» или «Нет»."
                        )

                    result = {
                        "success": False,
                        "eligible": eligibility.get("eligible", False),
                        "reason": eligibility.get("reason"),
                        "amount": eligibility.get("amount"),
                        "pending_confirmation": bool(eligibility.get("eligible"))
                    }

                else:
                    result = execute_tool(name, arguments)

            except (ValueError, KeyError, TypeError) as error:
                result = {
                    "error": f"Некорректный вызов инструмента: {error}"
                }

            if metrics is not None:
                trace_arguments = arguments.copy()

                record_trace(
                    "tool_result",
                    iteration,
                    tool_name=name,
                    result=summarize_tool_result(result)
                )

                if "email" in trace_arguments:
                    trace_arguments["email"] = mask_email(
                        trace_arguments["email"]
                    )

                metrics["tool_calls"].append({
                    "tool_name": (
                        "check_refund_eligibility"
                        if name == "create_refund"
                        else name
                    ),
                    "arguments": trace_arguments,
                    "result": summarize_tool_result(result)
                })

            history.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": name,
                "content": json.dumps(
                    result,
                    ensure_ascii=False
                )
            })
            
        if refund_prompt is not None:
            record_trace(
                "final_answer",
                iteration,
                content=refund_prompt
            )
            history.append({
                "role": "assistant",
                "content": refund_prompt
            })

            if metrics is not None:
                metrics["elapsed_seconds"] = round(
                    time.perf_counter() - start_time, 3
                )

            return refund_prompt

    answer = (
        "Не удалось завершить обработку запроса за допустимое "
        "количество шагов. Попробуйте уточнить вопрос."
    )

    record_trace(
        "iteration_limit",
        MAX_ITERATIONS,
        content=answer
    )

    history.append({
        "role": "assistant",
        "content": answer
    })

    if metrics is not None:
        metrics["elapsed_seconds"] = round(
            time.perf_counter() - start_time, 3
        )

    return answer


def main():

    history = [{
        "role": "system",
        "content": load_system_prompt()
    }]

    pending_refund = {}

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
            answer = run_agent(
                user_text,
                history,
                pending_refund=pending_refund
            )
            print(f"\nАгент: {answer}\n")

        except Exception as error:
            print(f"\nОшибка при обработке запроса: {error}\n")


if __name__ == "__main__":
    main()
