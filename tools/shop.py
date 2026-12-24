from datetime import date

from tools.database import get_connection


SHOP_TODAY = date(2026, 12, 15)


def get_order_for_customer(email, order_id):
    with get_connection() as connection:
        order = connection.execute(
            """
            SELECT
                orders.id,
                orders.amount,
                orders.status,
                orders.created_at,
                orders.progress_pct,
                courses.title AS course_title,
                courses.start_date
            FROM orders
            JOIN customers
                ON orders.customer_id = customers.id
            JOIN courses
                ON orders.course_id = courses.id
            WHERE customers.email = ?
              AND orders.id = ?
            """,
            (email, order_id)
        ).fetchone()

        return dict(order) if order else None


def check_refund_eligibility(email, order_id):
    order = get_order_for_customer(email, order_id)

    if order is None:
        return {
            "eligible": False,
            "reason": "Заказ не найден у указанного покупателя"
        }

    if order["status"] == "cancelled":
        return {
            "eligible": False,
            "reason": "Заказ отменён, оплаченных средств нет"
        }

    if order["status"] == "refunded":
        return {
            "eligible": False,
            "reason": "По этому заказу возврат уже оформлен"
        }

    start_date = date.fromisoformat(order["start_date"])
    payment_date = date.fromisoformat(order["created_at"])

    if start_date > SHOP_TODAY:
        return {
            "eligible": True,
            "reason": "Курс ещё не начался",
            "amount": order["amount"]
        }

    if (
        payment_date >= date(2026, 12, 1)
        and order["progress_pct"] < 30
    ):
        return {
            "eligible": True,
            "reason": "Оплата произведена после 1 декабря, прогресс меньше 30%",
            "amount": order["amount"]
        }

    return {
        "eligible": False,
        "reason": "Условия возврата не выполнены"
    }



def create_refund(email, order_id):
    result = check_refund_eligibility(email, order_id)

    if not result["eligible"]:
        return {
            "success": False,
            "reason": result["reason"]
        }

    with get_connection() as connection:

        order = connection.execute(
            """
            SELECT orders.id, orders.status
            FROM orders
            JOIN customers
                ON orders.customer_id = customers.id
            WHERE customers.email = ?
              AND orders.id = ?
            """,
            (email, order_id)
        ).fetchone()

        if order is None or order["status"] != "paid":
            return {
                "success": False,
                "reason": "Заказ больше не доступен для возврата"
            }

        try:
            connection.execute(
                """
                INSERT INTO refunds (order_id, amount, created_at, reason)
                VALUES (?, ?, ?, ?)
                """,
                (
                    order_id,
                    result["amount"],
                    SHOP_TODAY.isoformat(),
                    result["reason"]
                )
            )

            connection.execute(
                """
                UPDATE orders
                SET status = 'refunded'
                WHERE id = ?
                """,
                (order_id,)
            )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

    return {
        "success": True,
        "order_id": order_id,
        "amount": result["amount"],
        "message": "Возврат оформлен. Деньги поступят на карту в течение 5–10 рабочих дней."
    }



def issue_certificate(email, order_id):
    with get_connection() as connection:

        order = connection.execute(
            """
            SELECT
                orders.id,
                orders.status,
                orders.progress_pct,
                courses.title AS course_title
            FROM orders
            JOIN customers
                ON orders.customer_id = customers.id
            JOIN courses
                ON orders.course_id = courses.id
            WHERE customers.email = ?
              AND orders.id = ?
            """,
            (email, order_id)
        ).fetchone()

        if order is None:
            return {
                "success": False,
                "reason": "Заказ не найден у указанного покупателя"
            }

        if order["status"] != "paid":
            return {
                "success": False,
                "reason": "Сертификат выдаётся только по оплаченному заказу"
            }

        certificate = connection.execute(
            """
            SELECT created_at
            FROM certificates
            WHERE order_id = ?
            """,
            (order_id,)
        ).fetchone()

        if certificate:
            return {
                "success": True,
                "already_issued": True,
                "created_at": certificate["created_at"],
                "message": "Сертификат уже выдан"
            }

        if order["progress_pct"] < 80:
            return {
                "success": False,
                "reason": (
                    f"Для получения сертификата необходимо пройти "
                    f"не менее 80% курса. Текущий прогресс: "
                    f"{order['progress_pct']}%"
                )
            }

        connection.execute(
            """
            INSERT INTO certificates (order_id, created_at)
            VALUES (?, ?)
            """,
            (order_id, SHOP_TODAY.isoformat())
        )

        return {
            "success": True,
            "already_issued": False,
            "order_id": order_id,
            "course_title": order["course_title"],
            "created_at": SHOP_TODAY.isoformat(),
            "message": "Сертификат успешно выдан"
        }
