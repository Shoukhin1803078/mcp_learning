"""MCP server #1: database. One tool to query a PostgreSQL employees table."""

import os
import time

import psycopg2
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("database")


def get_conn():
    """Connect to Postgres, retrying while the DB is still starting."""
    for _ in range(10):
        try:
            return psycopg2.connect(
                dbname=os.environ.get("DB_NAME", "learning_db"),
                user=os.environ.get("DB_USER", "postgres"),
                password=os.environ.get("DB_PASSWORD", "postgres"),
                host=os.environ.get("DB_HOST", "localhost"),
                port=os.environ.get("DB_PORT", "5432"),
            )
        except psycopg2.OperationalError:
            time.sleep(2)
    raise RuntimeError("Could not connect to Postgres")


def init_db():
    """Create and seed the employees table once."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS employees "
        "(id SERIAL PRIMARY KEY, name TEXT, department TEXT, salary INTEGER)"
    )
    cur.execute("SELECT COUNT(*) FROM employees")
    if cur.fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO employees (name, department, salary) VALUES (%s, %s, %s)",
            [
                ("Alice", "Engineering", 120000),
                ("Bob", "Engineering", 95000),
                ("Carol", "Sales", 80000),
                ("Dave", "Marketing", 70000),
                ("Eve", "Sales", 110000),
            ],
        )
    conn.commit()
    conn.close()


@mcp.tool()
def query_database(sql: str) -> str:
    """Run a read-only SQL SELECT. Schema: employees(id, name, department, salary)."""
    if not sql.strip().lower().startswith("select"):
        return "Error: only SELECT queries are allowed."
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql)
        return str(cur.fetchall())
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    mcp.run(transport="stdio")
