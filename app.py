"""
校园图书借阅管理系统 (Campus Library System)
作者：杨开
学号：2024214414
技术栈：FastAPI + SQLite + HTML/JS
"""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "library.db"

app = FastAPI(title="校园图书借阅管理系统", version="1.0.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'reader'
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            isbn TEXT UNIQUE NOT NULL,
            category_id INTEGER,
            total_stock INTEGER NOT NULL DEFAULT 1,
            available_stock INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS borrow_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            borrow_time TEXT NOT NULL,
            due_time TEXT NOT NULL,
            return_time TEXT,
            status TEXT NOT NULL DEFAULT '借阅中',
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (book_id) REFERENCES books(id)
        );

        CREATE TABLE IF NOT EXISTS operation_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operator TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT,
            created_at TEXT NOT NULL
        );
        """
    )

    # 初始化默认分类
    categories = ["计算机科学", "软件工程", "文学经典", "人工智能"]
    for c in categories:
        cur.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (c,))

    # 初始化默认用户（读者 + 管理员）
    cur.execute(
        "INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, ?)",
        ("admin", "123456", "admin"),
    )
    cur.execute(
        "INSERT OR IGNORE INTO users (username, password, role) VALUES (?, ?, ?)",
        ("yangkai", "123456", "reader"),
    )

    # 初始化示例图书
    cur.execute("SELECT COUNT(*) FROM books")
    if cur.fetchone()[0] == 0:
        sample_books = [
            ("深入理解计算机系统 (CS:APP)", "Randal E. Bryant", "9787111544937", 1, 5, 5),
            ("软件工程：实践者的研究方法", "Roger S. Pressman", "9787111552406", 2, 4, 4),
            ("数据库系统概念", "Abraham Silberschatz", "9787111647102", 1, 3, 3),
            ("人工智能：现代方法", "Stuart Russell", "9787115583017", 4, 4, 4),
            ("卡拉马佐夫兄弟", "陀思妥耶夫斯基", "9787532768813", 3, 2, 2),
        ]
        cur.executemany(
            """
            INSERT INTO books (title, author, isbn, category_id, total_stock, available_stock)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            sample_books,
        )

    conn.commit()
    conn.close()


def log_action(conn, operator: str, action: str, detail: str):
    conn.execute(
        "INSERT INTO operation_logs (operator, action, detail, created_at) VALUES (?, ?, ?, ?)",
        (operator, action, detail, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )


init_db()


# ---------- Pydantic 模型 ----------
class AuthRequest(BaseModel):
    username: str
    password: str


class BookCreate(BaseModel):
    title: str
    author: str
    isbn: str
    category_id: int = 1
    total_stock: int = 3
    operator: str = "admin"


class BorrowRequest(BaseModel):
    user_id: int
    book_id: int


# ---------- 页面入口 ----------
@app.get("/")
def serve_index():
    return FileResponse(BASE_DIR / "static" / "index.html")


# ---------- 用户认证接口 ----------
@app.post("/api/register")
def register(req: AuthRequest):
    if not req.username.strip() or not req.password.strip():
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")
    conn = get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, 'reader')",
            (req.username.strip(), req.password.strip()),
        )
        log_action(conn, req.username.strip(), "用户注册", "新读者注册成功")
        conn.commit()
        return {"id": cur.lastrowid, "username": req.username.strip(), "role": "reader"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="用户名已存在")
    finally:
        conn.close()


@app.post("/api/login")
def login(req: AuthRequest):
    conn = get_conn()
    user = conn.execute(
        "SELECT id, username, role FROM users WHERE username = ? AND password = ?",
        (req.username.strip(), req.password.strip()),
    ).fetchone()
    conn.close()
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return dict(user)


# ---------- 图书管理接口 ----------
@app.get("/api/categories")
def list_categories():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM categories ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/books")
def list_books(keyword: Optional[str] = ""):
    conn = get_conn()
    kw = f"%{(keyword or '').strip()}%"
    rows = conn.execute(
        """
        SELECT b.*, c.name AS category_name
        FROM books b
        LEFT JOIN categories c ON b.category_id = c.id
        WHERE b.title LIKE ? OR b.author LIKE ? OR b.isbn LIKE ?
        ORDER BY b.id DESC
        """,
        (kw, kw, kw),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/books")
def add_book(book: BookCreate):
    if book.total_stock < 1:
        raise HTTPException(status_code=400, detail="库存必须大于 0")
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO books (title, author, isbn, category_id, total_stock, available_stock)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                book.title.strip(),
                book.author.strip(),
                book.isbn.strip(),
                book.category_id,
                book.total_stock,
                book.total_stock,
            ),
        )
        log_action(conn, book.operator, "新增图书", f"入库《{book.title}》({book.total_stock}本)")
        conn.commit()
        return {"id": cur.lastrowid, "message": "图书添加成功"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="ISBN 已存在")
    finally:
        conn.close()


@app.delete("/api/books/{book_id}")
def delete_book(book_id: int, operator: str = "admin"):
    conn = get_conn()
    book = conn.execute("SELECT title FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        conn.close()
        raise HTTPException(status_code=404, detail="图书不存在")
    active = conn.execute(
        "SELECT COUNT(*) FROM borrow_records WHERE book_id = ? AND status = '借阅中'",
        (book_id,),
    ).fetchone()[0]
    if active > 0:
        conn.close()
        raise HTTPException(status_code=400, detail="该书尚有未归还记录，无法下架")
    conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
    log_action(conn, operator, "下架图书", f"删除《{book['title']}》")
    conn.commit()
    conn.close()
    return {"message": "图书已下架"}


# ---------- 借阅与归还接口 ----------
@app.post("/api/borrow")
def borrow_book(req: BorrowRequest):
    conn = get_conn()
    user = conn.execute("SELECT username FROM users WHERE id = ?", (req.user_id,)).fetchone()
    book = conn.execute("SELECT * FROM books WHERE id = ?", (req.book_id,)).fetchone()
    if not user or not book:
        conn.close()
        raise HTTPException(status_code=404, detail="用户或图书不存在")
    if book["available_stock"] <= 0:
        conn.close()
        raise HTTPException(status_code=400, detail="当前图书库存不足")

    now = datetime.now()
    due = now + timedelta(days=30)
    conn.execute(
        "UPDATE books SET available_stock = available_stock - 1 WHERE id = ?",
        (req.book_id,),
    )
    conn.execute(
        """
        INSERT INTO borrow_records (user_id, book_id, borrow_time, due_time, status)
        VALUES (?, ?, ?, ?, '借阅中')
        """,
        (
            req.user_id,
            req.book_id,
            now.strftime("%Y-%m-%d %H:%M:%S"),
            due.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    log_action(conn, user["username"], "借阅图书", f"借阅《{book['title']}》")
    conn.commit()
    conn.close()
    return {"message": f"成功借阅《{book['title']}》"}


@app.post("/api/return/{record_id}")
def return_book(record_id: int):
    conn = get_conn()
    rec = conn.execute(
        """
        SELECT r.*, u.username, b.title
        FROM borrow_records r
        JOIN users u ON r.user_id = u.id
        JOIN books b ON r.book_id = b.id
        WHERE r.id = ?
        """,
        (record_id,),
    ).fetchone()
    if not rec:
        conn.close()
        raise HTTPException(status_code=404, detail="借阅记录不存在")
    if rec["status"] == "已归还":
        conn.close()
        raise HTTPException(status_code=400, detail="该图书已归还")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE borrow_records SET status = '已归还', return_time = ? WHERE id = ?",
        (now_str, record_id),
    )
    conn.execute(
        "UPDATE books SET available_stock = available_stock + 1 WHERE id = ?",
        (rec["book_id"],),
    )
    log_action(conn, rec["username"], "归还图书", f"归还《{rec['title']}》")
    conn.commit()
    conn.close()
    return {"message": f"已归还《{rec['title']}》"}


@app.get("/api/records")
def list_records(user_id: Optional[int] = None):
    conn = get_conn()
    if user_id:
        rows = conn.execute(
            """
            SELECT r.*, u.username, b.title, b.author
            FROM borrow_records r
            JOIN users u ON r.user_id = u.id
            JOIN books b ON r.book_id = b.id
            WHERE r.user_id = ?
            ORDER BY r.id DESC
            """,
            (user_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT r.*, u.username, b.title, b.author
            FROM borrow_records r
            JOIN users u ON r.user_id = u.id
            JOIN books b ON r.book_id = b.id
            ORDER BY r.id DESC
            """
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/logs")
def list_logs():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM operation_logs ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()
    return [dict(r) for r in rows]
