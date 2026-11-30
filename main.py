import os
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import mysql.connector
from typing import Any, cast
from datetime import date

IMAGES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
SORT_OPTIONS = ["Без сортировки", "Цена по возрастанию", "Цена по убыванию"]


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


def load_image(file_name):
    if file_name and os.path.isfile(os.path.join(IMAGES_DIR, file_name)):
        try:
            return tk.PhotoImage(file=os.path.join(IMAGES_DIR, file_name))
        except tk.TclError:
            pass
    try:
        return tk.PhotoImage(file=os.path.join(IMAGES_DIR, "picture.png"))
    except tk.TclError:
        return None


def get_fio(user):
    parts = [user["last_name"], user["first_name"], user["patronymic"] or ""]
    return " ".join(parts).strip()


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


class LoginWindow:
    def __init__(self, root):
        self.root = root
        root.title("ТехноСфера - вход")
        root.geometry("350x220")
        root.resizable(False, False)

        tk.Label(root, text="ТехноСфера", font=("Arial", 18, "bold")).pack(pady=15)
        tk.Label(root, text="Логин:").pack()
        self.login_entry = tk.Entry(root, width=30)
        self.login_entry.pack(pady=5)
        self.login_entry.bind("<Return>", lambda event: self.login())

        tk.Button(root, text="Войти", width=20, command=self.login).pack(pady=5)
        tk.Button(root, text="Войти как гость", width=20, command=self.guest).pack()

    def login(self):
        login = self.login_entry.get().strip()
        if not login:
            messagebox.showwarning("Вход", "Введите логин")
            return
        try:
            user = find_user(login)
        except Exception as error:
            messagebox.showerror("Ошибка", "Нет подключения к базе данных\n" + str(error))
            return
        if user is None:
            messagebox.showerror("Вход", "Пользователь с таким логином не найден")
            return
        self.open_catalog(user)

    def guest(self):
        self.open_catalog(None)

    def open_catalog(self, user):
        self.login_entry.delete(0, tk.END)
        self.root.withdraw()
        CatalogWindow(self.root, user)


class CatalogWindow:
    def __init__(self, root, user):
        self.root = root
        self.user = user
        self.images = []
        self.cart = []

        self.win = tk.Toplevel(root)
        self.win.title("ТехноСфера - каталог")
        self.win.geometry("1000x680")
        self.win.protocol("WM_DELETE_WINDOW", self.logout)

        top = tk.Frame(self.win)
        top.pack(fill=tk.X, padx=10, pady=5)
        tk.Label(top, text="Каталог товаров", font=("Arial", 16, "bold")).pack(side=tk.LEFT)
        tk.Button(top, text="Выход", command=self.logout).pack(side=tk.RIGHT, padx=5)

        user_text = get_fio(user) + " | " + user["role"] if user else "Гость"
        tk.Label(top, text=user_text, font=("Arial", 11)).pack(side=tk.RIGHT, padx=5)

        if user:
            tools = tk.Frame(self.win)
            tools.pack(fill=tk.X, padx=10, pady=5)

            tk.Label(tools, text="Поиск:").pack(side=tk.LEFT)
            self.search_var = tk.StringVar()
            self.search_var.trace_add("write", lambda *args: self.refresh())
            tk.Entry(tools, textvariable=self.search_var, width=22).pack(side=tk.LEFT, padx=5)

            tk.Label(tools, text="Категория:").pack(side=tk.LEFT)
            self.category_box = ttk.Combobox(tools, state="readonly", width=17)
            self.category_box["values"] = ["Все категории"] + get_categories()
            self.category_box.current(0)
            self.category_box.bind("<<ComboboxSelected>>", lambda event: self.refresh())
            self.category_box.pack(side=tk.LEFT, padx=5)

            tk.Label(tools, text="Сортировка:").pack(side=tk.LEFT)
            self.sort_box = ttk.Combobox(tools, state="readonly", width=19, values=SORT_OPTIONS)
            self.sort_box.current(0)
            self.sort_box.bind("<<ComboboxSelected>>", lambda event: self.refresh())
            self.sort_box.pack(side=tk.LEFT, padx=5)

            tk.Button(tools, text="Корзина", command=self.show_cart).pack(side=tk.RIGHT, padx=4)
            if user["role"] in ("Менеджер", "Администратор"):
                tk.Button(tools, text="Заказы", command=self.show_orders).pack(side=tk.RIGHT, padx=4)

        holder = tk.Frame(self.win)
        holder.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.canvas = tk.Canvas(holder, highlightthickness=0)
        scroll = tk.Scrollbar(holder, orient=tk.VERTICAL, command=self.canvas.yview)
        self.list_frame = tk.Frame(self.canvas)
        self.list_frame.bind(
            "<Configure>",
            lambda event: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.win.bind_all("<MouseWheel>", lambda event: self.canvas.yview_scroll(int(-event.delta / 120), "units"))
        self.refresh()

    def refresh(self):
        for child in self.list_frame.winfo_children():
            child.destroy()
        self.images = []
        try:
            if self.user:
                products = get_products(
                    self.search_var.get(), self.category_box.get(), self.sort_box.get()
                )
            else:
                products = get_products()
        except Exception as error:
            messagebox.showerror("Ошибка", "Не удалось загрузить каталог\n" + str(error))
            return
        if not products:
            tk.Label(self.list_frame, text="Ничего не найдено").pack(pady=20)
        for product in products:
            self.add_card(product)

    def add_card(self, product):
        card = tk.Frame(self.list_frame, bd=1, relief=tk.SOLID, padx=5, pady=5)
        card.pack(fill=tk.X, pady=4)

        img = load_image(product["image"])
        if img:
            self.images.append(img)
            tk.Label(card, image=img).pack(side=tk.LEFT, padx=5)

        info = tk.Frame(card)
        info.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        tk.Label(info, text=product["category"] + " | " + product["subcategory"], fg="gray").pack(anchor="w")
        tk.Label(info, text=product["name"], font=("Arial", 12, "bold")).pack(anchor="w")
        tk.Label(info, text="Производитель: " + product["manufacturer"]).pack(anchor="w")
        tk.Label(info, text=product["description"] or "").pack(anchor="w")
        tk.Label(info, text="Характеристики: " + (product["specs"] or "")).pack(anchor="w")

        right = tk.Frame(card)
        right.pack(side=tk.RIGHT, padx=10)
        tk.Label(right, text=f"{product['price']:.2f} руб.", font=("Arial", 13, "bold")).pack()

        available = [item for item in product["stock"] if item["quantity"] > 0]
        if available:
            choices = [f"{item['value']} (доступно: {item['quantity']})" for item in available]
            mod_box = ttk.Combobox(right, state="readonly", width=25, values=choices)
            mod_box.current(0)
            mod_box.pack(pady=3)
            qty = tk.Spinbox(right, from_=1, to=available[0]["quantity"], width=5)
            qty.pack(pady=3)

            def select_mod(event=None):
                index = mod_box.current()
                qty.config(to=available[index]["quantity"])
                if int(qty.get()) > available[index]["quantity"]:
                    qty.delete(0, tk.END)
                    qty.insert(0, "1")

            mod_box.bind("<<ComboboxSelected>>", select_mod)

            if self.user:
                tk.Button(
                    right, text="В корзину",
                    command=lambda p=product, a=available, b=mod_box, q=qty:
                    self.add_to_cart(p, a[b.current()], q.get())
                ).pack(pady=4)
        else:
            tk.Label(right, text="Нет в наличии", fg="red").pack(pady=5)

    def add_to_cart(self, product, stock, quantity):
        try:
            quantity = int(quantity)
            if quantity < 1 or quantity > stock["quantity"]:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Корзина", "Укажите допустимое количество")
            return
        for item in self.cart:
            if item["stock_id"] == stock["id"]:
                if item["quantity"] + quantity > stock["quantity"]:
                    messagebox.showwarning("Корзина", "Недостаточно товара")
                    return
                item["quantity"] += quantity
                break
        else:
            self.cart.append({
                "stock_id": stock["id"], "name": product["name"],
                "modification": stock["value"], "quantity": quantity,
                "price": product["price"]
            })
        messagebox.showinfo("Корзина", "Товар добавлен")

    def show_cart(self):
        if not self.cart:
            messagebox.showinfo("Корзина", "Корзина пуста")
            return
        win = tk.Toplevel(self.win)
        win.title("Корзина")
        win.geometry("650x400")
        tree = ttk.Treeview(win, columns=("name", "mod", "qty", "price"), show="headings")
        for col, title, width in [
            ("name", "Товар", 210), ("mod", "Модификация", 130),
            ("qty", "Количество", 90), ("price", "Цена", 100)
        ]:
            tree.heading(col, text=title)
            tree.column(col, width=width)
        tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        def refresh_cart():
            tree.delete(*tree.get_children())
            for item in self.cart:
                tree.insert("", tk.END, iid=str(item["stock_id"]), values=(
                    item["name"], item["modification"], item["quantity"], item["price"]
                ))
            total = sum(x["quantity"] * x["price"] for x in self.cart)
            total_label.config(text=f"Итого: {total:.2f} руб.")

        def remove_item():
            selected = tree.selection()
            if selected:
                stock_id = int(selected[0])
                self.cart = [x for x in self.cart if x["stock_id"] != stock_id]
                refresh_cart()

        def change_quantity():
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("Корзина", "Выберите товар")
                return
            stock_id = int(selected[0])
            item = next(x for x in self.cart if x["stock_id"] == stock_id)
            new_qty = simpledialog.askinteger(
                "Количество", "Новое количество:", initialvalue=item["quantity"],
                minvalue=1, parent=win
            )
            if new_qty is None:
                return
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT quantity FROM stock_items WHERE id = %s", (stock_id,))
            available = cursor.fetchone()[0]
            cursor.close()
            conn.close()
            if new_qty > available:
                messagebox.showwarning("Корзина", "На складе недостаточно товара")
                return
            item["quantity"] = new_qty
            refresh_cart()

        bottom = tk.Frame(win)
        bottom.pack(fill=tk.X, padx=8, pady=5)
        tk.Button(bottom, text="Изменить количество", command=change_quantity).pack(side=tk.LEFT)
        tk.Button(bottom, text="Удалить позицию", command=remove_item).pack(side=tk.LEFT, padx=4)
        total_label = tk.Label(bottom, font=("Arial", 11, "bold"))
        total_label.pack(side=tk.LEFT, padx=15)

        def checkout():
            if self.user["role"] == "Авторизованный пользователь":
                customer_id = self.user["id"]
                self.finish_order(customer_id, win)
            else:
                customers = get_customers()
                if not customers:
                    messagebox.showerror("Заказ", "Нет клиентов в базе")
                    return
                choose = tk.Toplevel(win)
                choose.title("Клиент заказа")
                choose.geometry("350x130")
                tk.Label(choose, text="Выберите клиента:").pack(pady=8)
                names = [f"{get_fio(c)} (ID {c['id']})" for c in customers]
                box = ttk.Combobox(choose, state="readonly", values=names, width=38)
                box.current(0)
                box.pack(pady=5)

                def confirm():
                    self.finish_order(customers[box.current()]["id"], win)
                    choose.destroy()
                tk.Button(choose, text="Создать заказ", command=confirm).pack(pady=5)

        tk.Button(bottom, text="Оформить заказ", command=checkout).pack(side=tk.RIGHT)
        refresh_cart()

    def finish_order(self, customer_id, cart_window):
        try:
            order_id = create_order(customer_id, self.cart)
            self.cart = []
            cart_window.destroy()
            messagebox.showinfo("Заказ", f"Заказ №{order_id} оформлен")
            self.refresh()
        except Exception as error:
            messagebox.showerror("Ошибка", str(error))

    def show_orders(self):
        win = tk.Toplevel(self.win)
        win.title("Заказы")
        win.geometry("750x450")
        tree = ttk.Treeview(win, columns=("date", "fio", "total"), show="headings")
        tree.heading("date", text="Дата заказа")
        tree.heading("fio", text="ФИО клиента")
        tree.heading("total", text="Сумма, руб.")
        tree.column("date", width=120)
        tree.column("fio", width=300)
        tree.column("total", width=130)
        tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        def refresh_orders():
            tree.delete(*tree.get_children())
            for order in get_orders():
                tree.insert("", tk.END, iid=str(order["id"]), values=(
                    order["order_date"], order["fio"], f"{order['total']:.2f}"
                ))

        def selected_order():
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("Заказы", "Выберите заказ")
                return None
            return int(selected[0])

        def details():
            order_id = selected_order()
            if order_id is None:
                return
            items = get_order_items(order_id)
            detail = tk.Toplevel(win)
            detail.title(f"Заказ №{order_id}")
            detail.geometry("650x350")
            item_tree = ttk.Treeview(
                detail, columns=("name", "mod", "qty", "price", "sum"), show="headings"
            )
            for col, title, width in [
                ("name", "Товар", 190), ("mod", "Модификация", 110),
                ("qty", "Кол-во", 65), ("price", "Цена", 90), ("sum", "Сумма", 90)
            ]:
                item_tree.heading(col, text=title)
                item_tree.column(col, width=width)
            item_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
            for item in items:
                item_tree.insert("", tk.END, iid=str(item["id"]), values=(
                    item["name"], item["modification"], item["quantity"],
                    f"{item['unit_price']:.2f}", f"{item['total']:.2f}"
                ))

            if self.user["role"] == "Администратор":
                def remove_position():
                    selected = item_tree.selection()
                    if not selected:
                        messagebox.showwarning("Заказ", "Выберите позицию")
                        return
                    if messagebox.askyesno("Подтверждение", "Удалить позицию из заказа?"):
                        delete_order_item(int(selected[0]))
                        detail.destroy()
                        refresh_orders()
                        details()
                tk.Button(detail, text="Удалить позицию", command=remove_position).pack(pady=5)

        def remove_order():
            order_id = selected_order()
            if order_id is not None and messagebox.askyesno(
                "Подтверждение", "Удалить заказ? Количество товара вернется на склад."
            ):
                delete_order(order_id)
                refresh_orders()

        buttons = tk.Frame(win)
        buttons.pack(fill=tk.X, padx=8, pady=5)
        tk.Button(buttons, text="Состав заказа", command=details).pack(side=tk.LEFT, padx=3)
        tk.Button(buttons, text="Удалить заказ", command=remove_order).pack(side=tk.LEFT, padx=3)

        if self.user["role"] == "Администратор":
            def edit_date():
                order_id = selected_order()
                if order_id is None:
                    return
                new_date = simpledialog.askstring(
                    "Изменить дату", "Введите дату в формате ГГГГ-ММ-ДД:", parent=win
                )
                if new_date:
                    try:
                        date.fromisoformat(new_date)
                        change_order_date(order_id, new_date)
                        refresh_orders()
                    except Exception:
                        messagebox.showerror("Ошибка", "Неверная дата")
            tk.Button(buttons, text="Изменить дату", command=edit_date).pack(side=tk.LEFT, padx=3)

        if self.user["role"] == "Менеджер":
            tk.Button(
                buttons, text="Добавить заказ", command=self.show_cart
            ).pack(side=tk.RIGHT, padx=3)

        refresh_orders()

    def logout(self):
        self.win.unbind_all("<MouseWheel>")
        self.win.destroy()
        self.root.deiconify()


if __name__ == "__main__":
    root = tk.Tk()
    LoginWindow(root)
    root.mainloop()
