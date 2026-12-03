import mysql.connector
from typing import Any, cast
from datetime import date

def get_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="technosfera"
    )

def find_user(login):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT u.id, u.last_name, u.first_name, u.patronymic, r.name AS role
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.login = %s
    """, (login,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    return user

def get_categories():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT name FROM categories ORDER BY name")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [row["name"] for row in rows]


def get_products(search="", category="Все категории", sort="Без сортировки"):
    sql = """
        SELECT p.id, p.name, p.image, p.description, p.specs, p.price,
               c.name AS category, s.name AS subcategory, m.name AS manufacturer
        FROM products p
        JOIN subcategories s ON s.id = p.subcategory_id
        JOIN categories c ON c.id = s.category_id
        JOIN manufacturers m ON m.id = p.manufacturer_id
        WHERE (p.name LIKE %s OR p.description LIKE %s)
    """
    params = ["%" + search + "%", "%" + search + "%"]

    if category != "Все категории":
        sql += " AND c.name = %s"
        params.append(category)

    if sort == "Цена по возрастанию":
        sql += " ORDER BY p.price ASC"
    elif sort == "Цена по убыванию":
        sql += " ORDER BY p.price DESC"
    else:
        sql += " ORDER BY p.id"

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(sql, params)
    products = cast(list[dict[str, Any]], cursor.fetchall())

    cursor.execute("""
        SELECT si.id, si.product_id, si.quantity, md.value
        FROM stock_items si
        JOIN modifications md ON md.id = si.modification_id
        ORDER BY md.value
    """)
    stock = cast(list[dict[str, Any]], cursor.fetchall())
    cursor.close()
    conn.close()

    for product in products:
        product["stock"] = [item for item in stock if item["product_id"] == product["id"]]
    return products

def get_customers():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT id, last_name, first_name, patronymic
        FROM users WHERE role_id = 3 ORDER BY last_name
    """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def create_order(user_id, cart):
    if not cart:
        raise ValueError("Корзина пуста")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.start_transaction()
        for item in cart:
            cursor.execute(
                "SELECT quantity FROM stock_items WHERE id = %s FOR UPDATE",
                (item["stock_id"],)
            )
            row = cursor.fetchone()
            if not row or row[0] < item["quantity"]:
                raise ValueError("Недостаточно товара на складе: " + item["name"])

        cursor.execute(
            "INSERT INTO orders (order_date, user_id) VALUES (%s, %s)",
            (date.today(), user_id)
        )
        order_id = cursor.lastrowid

        for item in cart:
            cursor.execute("""
                INSERT INTO order_items (order_id, stock_item_id, quantity, unit_price)
                VALUES (%s, %s, %s, %s)
            """, (order_id, item["stock_id"], item["quantity"], item["price"]))
            cursor.execute(
                "UPDATE stock_items SET quantity = quantity - %s WHERE id = %s",
                (item["quantity"], item["stock_id"])
            )
        conn.commit()
        return order_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()

def get_orders():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT o.id, o.order_date,
               CONCAT_WS(' ', u.last_name, u.first_name, u.patronymic) AS fio,
               COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS total
        FROM orders o
        JOIN users u ON u.id = o.user_id
        LEFT JOIN order_items oi ON oi.order_id = o.id
        GROUP BY o.id, o.order_date, u.last_name, u.first_name, u.patronymic
        ORDER BY o.id DESC
    """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows


def get_order_items(order_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT oi.id, oi.quantity, oi.unit_price,
               p.name, md.value AS modification,
               oi.quantity * oi.unit_price AS total
        FROM order_items oi
        JOIN stock_items si ON si.id = oi.stock_item_id
        JOIN products p ON p.id = si.product_id
        JOIN modifications md ON md.id = si.modification_id
        WHERE oi.order_id = %s
        ORDER BY oi.id
    """, (order_id,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def delete_order(order_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.start_transaction()
        cursor.execute("""
            SELECT stock_item_id, quantity FROM order_items WHERE order_id = %s
        """, (order_id,))
        for stock_id, quantity in cursor.fetchall():
            cursor.execute(
                "UPDATE stock_items SET quantity = quantity + %s WHERE id = %s",
                (quantity, stock_id)
            )
        cursor.execute("DELETE FROM orders WHERE id = %s", (order_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def change_order_date(order_id, new_date):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE orders SET order_date = %s WHERE id = %s", (new_date, order_id))
    conn.commit()
    cursor.close()
    conn.close()


def delete_order_item(item_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.start_transaction()
        cursor.execute("""
            SELECT stock_item_id, quantity FROM order_items WHERE id = %s
        """, (item_id,))
        row = cursor.fetchone()
        if row:
            cursor.execute(
                "UPDATE stock_items SET quantity = quantity + %s WHERE id = %s",
                (row[1], row[0])
            )
            cursor.execute("DELETE FROM order_items WHERE id = %s", (item_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()