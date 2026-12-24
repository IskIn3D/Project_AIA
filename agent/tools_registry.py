from tools.database import get_customer_orders
from tools.shop import (
    get_order_for_customer,
    check_refund_eligibility,
    create_refund,
    issue_certificate,
)


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "get_customer_orders",
            "description": "Показывает все заказы покупателя по его email.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string"}
                },
                "required": ["email"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_for_customer",
            "description": "Находит конкретный заказ покупателя по email и номеру заказа.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string"},
                    "order_id": {"type": "string"}
                },
                "required": ["email", "order_id"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "check_refund_eligibility",
            "description": "Проверяет, имеет ли покупатель право на возврат.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string"},
                    "order_id": {"type": "string"}
                },
                "required": ["email", "order_id"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_refund",
            "description": "Оформляет возврат денежных средств, если условия выполнены.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string"},
                    "order_id": {"type": "string"}
                },
                "required": ["email", "order_id"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "issue_certificate",
            "description": "Проверяет условия и выдаёт сертификат покупателю.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string"},
                    "order_id": {"type": "string"}
                },
                "required": ["email", "order_id"],
                "additionalProperties": False
            }
        }
    }
]


TOOL_FUNCTIONS = {
    "get_customer_orders": get_customer_orders,
    "get_order_for_customer": get_order_for_customer,
    "check_refund_eligibility": check_refund_eligibility,
    "create_refund": create_refund,
    "issue_certificate": issue_certificate,
}


def execute_tool(name, arguments):

    if name not in TOOL_FUNCTIONS:
        return {
            "error": f"Неизвестный инструмент: {name}"
        }

    try:
        return TOOL_FUNCTIONS[name](**arguments)
    except TypeError:
        return {
            "error": "Некорректные параметры инструмента"
        }
