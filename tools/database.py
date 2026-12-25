import os
import sqlite3
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def get_db_path():
    return Path(
        os.getenv("SHOP_DB_PATH", str(BASE_DIR / "shop.db"))
    )


def get_connection():
    connection = sqlite3.connect(get_db_path())
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def get_customer_by_email(email):
    with get_connection() as connection:
        customer = connection.execute(
            """
            SELECT id, name, email
            FROM customers
            WHERE email = ?
            """,
            (email,)
        ).fetchone()

        return dict(customer) if customer else None


def get_customer_orders(email):
    with get_connection() as connection:
        orders = connection.execute(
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
            ORDER BY orders.created_at DESC
            """,
            (email,)
        ).fetchall()

        return [dict(order) for order in orders]
