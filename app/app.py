import os
import time

import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)

DB_DSN = os.environ.get(
    "DATABASE_URL", "dbname=books user=books password=books host=db"
)

SEED_BOOKS = [
    ("Dune", "Frank Herbert", 1965),
    ("Neuromancer", "William Gibson", 1984),
    ("The Left Hand of Darkness", "Ursula K. Le Guin", 1969),
]


def get_conn():
    return psycopg2.connect(DB_DSN)


def init_db():
    # `db`'s image pull + first-run initdb can take well over the 20s this
    # used to budget (10 attempts * 2s) on a cold ACI start -- observed in
    # practice causing `web` to exit 1 before `db` was ready, which is
    # fatal for the whole session since ACI container groups have no
    # compose-style `depends_on: condition: service_healthy` and this
    # project's restart_policy is Never (one lost race kills the session
    # permanently, not just this container). 90s matches the UX's own
    # "can take up to a minute" cold-start budget with a bit of margin.
    for attempt in range(45):
        try:
            conn = get_conn()
            break
        except psycopg2.OperationalError:
            time.sleep(2)
    else:
        raise RuntimeError("could not connect to database")

    with conn, conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS books (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                year INTEGER NOT NULL
            )
            """
        )
        cur.execute("SELECT COUNT(*) FROM books")
        (count,) = cur.fetchone()
        if count == 0:
            cur.executemany(
                "INSERT INTO books (title, author, year) VALUES (%s, %s, %s)",
                SEED_BOOKS,
            )
    conn.close()


@app.route("/", methods=["GET"])
def list_books():
    conn = get_conn()
    with conn, conn.cursor() as cur:
        cur.execute("SELECT id, title, author, year FROM books ORDER BY id")
        rows = cur.fetchall()
    conn.close()
    books = [
        {"id": r[0], "title": r[1], "author": r[2], "year": r[3]} for r in rows
    ]
    return jsonify(books)


@app.route("/", methods=["POST"])
def add_book():
    data = request.get_json(force=True)
    title = data["title"]
    author = data["author"]
    year = data["year"]

    conn = get_conn()
    with conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO books (title, author, year) VALUES (%s, %s, %s) RETURNING id",
            (title, author, year),
        )
        (new_id,) = cur.fetchone()
    conn.close()

    return jsonify({"id": new_id, "title": title, "author": author, "year": year}), 201


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
