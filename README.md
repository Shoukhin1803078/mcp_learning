# mcp_learning

# Project Structure

```
(venv) (base) mdalamintokder@Mds-MacBook-Air mcp_learning % tree
.
├── Dockerfile
├── Explain.md
├── README.md
├── app.py
├── docker-compose.yml
├── logs
│   └── docker-compose.log
├── mcp_server
│   ├── db_server.py
│   └── search_server.py
├── requirements.txt
└── start.sh
```


A simple **FastAPI** app that talks to **two MCP servers** and lets an OpenAI agent use their tools:

- `db_server.py` &rarr; `query_database` (PostgreSQL `employees` table)
- `search_server.py` &rarr; `web_search` (Tavily)

`app.py` connects to both servers over MCP (stdio) and exposes one endpoint.

## Setup

```bash
cp .env.example .env   # fill in OPENAI_API_KEY and TAVILY_API_KEY
```

## Run with Docker

```bash
docker compose up --build
```

## Run locally

```bash
pip install -r requirements.txt
uvicorn app:app --reload   # set DB_HOST=localhost in .env
```

## Try it

```bash
curl -X POST localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Which department has the highest average salary?"}'
```

Interactive docs: http://localhost:8000/docs



---

# Explanation


# MCP প্রজেক্ট ব্যাখ্যা (বাংলায়)

এই ডকুমেন্টে বুঝিয়ে দেওয়া হলো পুরো প্রজেক্টটা কীভাবে কাজ করে — বিশেষ করে **DB tool** কীভাবে কাজ করে।

---

## পুরো প্রজেক্টের কাঠামো (Architecture)

```
আপনি (HTTP request)
      │
      ▼
  app.py  (FastAPI + OpenAI agent)
      │   দুটি MCP server-এর সাথে stdio দিয়ে কথা বলে
      ├──────────────► mcp_server/db_server.py     → PostgreSQL (query_database tool)
      └──────────────► mcp_server/search_server.py → Tavily (web_search tool)
```

- **`app.py`** — FastAPI অ্যাপ। প্রশ্ন নেয়, LLM (OpenAI) চালায়, আর দুটো MCP server-এর tool ব্যবহার করতে দেয়।
- **`mcp_server/db_server.py`** — database MCP server (PostgreSQL query চালায়)।
- **`mcp_server/search_server.py`** — search MCP server (Tavily দিয়ে ওয়েব সার্চ)।

---

## DB Tool কীভাবে কাজ করে

এই `db_server.py` হলো একটা **MCP server** যেটার কাজ শুধু একটাই — PostgreSQL ডাটাবেজে query চালানো। চলুন অংশে অংশে দেখি।

### ১. MCP server তৈরি

```9:9:mcp_server/db_server.py
mcp = FastMCP("database")
```

`FastMCP("database")` দিয়ে একটা MCP server বানানো হলো, নাম দেওয়া হলো `"database"`। এই `mcp` অবজেক্টের মাধ্যমেই আমরা tool যোগ করবো।

### ২. ডাটাবেজে কানেকশন (`get_conn`)

```12:25:mcp_server/db_server.py
def get_conn():
    """Connect to Postgres, retrying while the DB is still starting."""
    for _ in range(10):
        try:
            return psycopg2.connect(
                dbname=os.environ.get("DB_NAME", "learning_db"),
                ...
            )
        except psycopg2.OperationalError:
            time.sleep(2)
    raise RuntimeError("Could not connect to Postgres")
```

- `psycopg2` হলো Python-এর PostgreSQL driver — এটা দিয়ে ডাটাবেজে কানেক্ট করা হয়।
- কানেকশনের তথ্য (নাম, ইউজার, পাসওয়ার্ড, host, port) আসে **environment variable** থেকে (`.env` ফাইলে যেগুলো লেখা আছে — `DB_HOST=db` ইত্যাদি)।
- **Retry logic:** Docker-এ app আর database একসাথে চালু হয়, কিন্তু database পুরোপুরি ready হতে কয়েক সেকেন্ড লাগে। তাই এখানে ১০ বার চেষ্টা করা হয়, প্রতিবার ব্যর্থ হলে ২ সেকেন্ড অপেক্ষা করে আবার চেষ্টা করে। ১০ বারেও না হলে error দেয়।

### ৩. টেবিল তৈরি ও sample data (`init_db`)

```28:49:mcp_server/db_server.py
def init_db():
    """Create and seed the employees table once."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS employees ..."
    )
    cur.execute("SELECT COUNT(*) FROM employees")
    if cur.fetchone()[0] == 0:
        cur.executemany(...)
    conn.commit()
    conn.close()
```

- `cursor` (`cur`) হলো এমন একটা টুল যেটা দিয়ে SQL কমান্ড পাঠানো ও ফলাফল পড়া যায়।
- প্রথমে `employees` নামে একটা টেবিল বানায় (যদি আগে থেকে না থাকে)।
- তারপর চেক করে টেবিল খালি কিনা (`COUNT(*) == 0`)। খালি হলে ৫ জন কর্মীর sample data ঢোকায় (Alice, Bob...)।
- `executemany` দিয়ে একসাথে অনেকগুলো row insert করা হয়। `%s` হলো placeholder — এতে SQL injection থেকে নিরাপদ থাকা যায়।
- `conn.commit()` মানে পরিবর্তনগুলো স্থায়ীভাবে database-এ সেভ করা।

### ৪. আসল Tool — `query_database` (সবচেয়ে গুরুত্বপূর্ণ অংশ)

```52:63:mcp_server/db_server.py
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
```

এটাই হলো **MCP tool** — এই অংশটাই LLM ব্যবহার করে।

- `@mcp.tool()` — এই decorator-টা সাধারণ একটা Python function-কে **MCP tool** বানিয়ে দেয়। ফলে LLM/agent এটাকে "tool" হিসেবে দেখতে পায় এবং call করতে পারে।
- **এই function-এর docstring খুব গুরুত্বপূর্ণ** — `"Run a read-only SQL SELECT. Schema: employees(id, name, department, salary)."` — এই বর্ণনাটা LLM পড়ে বুঝতে পারে tool-টা কী করে এবং টেবিলে কোন column আছে। তাই LLM জানে কীভাবে সঠিক SQL লিখতে হবে।
- **Safety check:** শুধু `SELECT` query চালাতে দেয়। কেউ `DELETE`/`DROP` দিলে block করে দেয় — যাতে data নষ্ট না হয়।
- `cur.execute(sql)` দিয়ে query চালায়, `cur.fetchall()` দিয়ে সব ফলাফল আনে, আর `str(...)` দিয়ে text বানিয়ে ফেরত দেয় (কারণ LLM-কে text-ই ফেরত দিতে হয়)।

### ৫. Server চালু করা

```66:68:mcp_server/db_server.py
if __name__ == "__main__":
    init_db()
    mcp.run(transport="stdio")
```

- প্রথমে `init_db()` — টেবিল ও data রেডি করে।
- তারপর `mcp.run(transport="stdio")` — server-টা **stdio** (standard input/output) দিয়ে চালু হয়। মানে এটা একটা subprocess হিসেবে চলে, আর `app.py` এই input/output পাইপ দিয়ে এর সাথে কথা বলে।

---

## Search Tool কীভাবে কাজ করে (সংক্ষেপে)

```9:18:mcp_server/search_server.py
@mcp.tool()
def web_search(query: str) -> str:
    """Search the web for up-to-date information about a topic."""
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    res = client.search(query=query, max_results=3)
    return "\n\n".join(...)
```

- DB tool-এর মতোই, এটাও একটা `@mcp.tool()` — শুধু পার্থক্য হলো এটা database-এর বদলে **Tavily** নামের একটা ওয়েব-সার্চ API ব্যবহার করে।
- LLM যখন বুঝতে পারে প্রশ্নের উত্তর ইন্টারনেটে আছে, তখন এই `web_search` tool-টা call করে।

---

## পুরো ফ্লো একসাথে (উদাহরণসহ)

ধরুন আপনি জিজ্ঞেস করলেন: **"Which department has the highest average salary?"**

```
১. app.py → LLM-কে question + tool list পাঠায়
২. LLM ভাবে: "এর উত্তর database-এ আছে, query_database tool লাগবে"
৩. LLM নিজেই SQL লিখে দেয়:
      SELECT department, AVG(salary) FROM employees
      GROUP BY department ORDER BY AVG(salary) DESC LIMIT 1
৪. MCP → db_server.py-এর query_database(sql) call করে
৫. db_server PostgreSQL-এ query চালায় → ফলাফল: [('Engineering', 107500)]
৬. এই raw ফলাফল আবার LLM-এর কাছে ফেরত যায়
৭. LLM সুন্দর ভাষায় উত্তর বানায়:
      "The Engineering department has the highest average salary ($107,500)."
```

**মূল মজার ব্যাপার:** আপনি কোডে কোনো SQL হার্ডকোড করেননি! LLM নিজেই docstring-এর schema দেখে বুঝে নেয় কোন column আছে, তারপর নিজে SQL লিখে tool-টা call করে। এটাই MCP-এর শক্তি — tool আলাদা একটা server-এ থাকে, আর LLM শুধু সিদ্ধান্ত নেয় কখন সেটা ব্যবহার করবে।

---

## মিলিয়ন ডেটা থাকলে db_server কীভাবে কাজ করবে

এখানেই বর্তমান সিম্পল কোডটা সমস্যায় পড়বে। চলুন বুঝি কী হয় আর কীভাবে ঠিক করা যায়।

### বর্তমান কোডে সমস্যা

```52:63:mcp_server/db_server.py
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
```

মিলিয়ন (লক্ষ লক্ষ) row থাকলে **তিনটা বড় সমস্যা** হবে:

1. **`cur.fetchall()` সব row একসাথে RAM-এ তুলে আনে।** LLM যদি লেখে `SELECT * FROM employees` আর টেবিলে ৫০ লক্ষ row থাকে, তাহলে container সব ৫০ লক্ষ row মেমোরিতে ধরার চেষ্টা করবে → ধীর হয়ে যাবে বা crash করবে (Out Of Memory)।

2. **ফলাফল text হিসেবে LLM-এর কাছে যায়।** LLM-এর একটা token limit আছে (~১২৮k token)। লক্ষ লক্ষ row কখনোই সেখানে আঁটবে না। request fail করবে বা প্রচুর খরচ হবে।

3. **Index না থাকায় query ধীর।** `WHERE department = 'Sales'` এর মতো query প্রতিবার পুরো টেবিল scan করবে (full table scan) → মিলিয়ন row-তে অনেক সময় লাগবে।

সংক্ষেপে: **বর্তমান কোড ৫ row-এর demo-র জন্য ঠিক আছে, কিন্তু মিলিয়ন row-এর জন্য নিরাপদ নয়।**

### মূল আইডিয়া

বড় ডেটার ক্ষেত্রে **কখনোই raw row সরাসরি LLM-কে পাঠাবেন না।** বরং:

- LLM-কে **aggregate** query লিখতে দিন (`COUNT`, `AVG`, `GROUP BY`) — যাতে অল্প একটা summary ফেরত আসে।
- **`LIMIT` জোর করে দিন** — যাতে ভুল করে `SELECT *` দিলেও লক্ষ লক্ষ row বের না হয়।
- ফেরত দেওয়ার আগে result-এর **সাইজ cap** করে দিন।
- **Index** + **statement timeout** যোগ করুন — যাতে query দ্রুত থাকে।

### যা পরিবর্তন করা উচিত

নিরাপদ `query_database` (সর্বোচ্চ কয়েকশো row, সাথে timeout):

```python
MAX_ROWS = 200  # LLM-কে এর বেশি row পাঠাবো না

@mcp.tool()
def query_database(sql: str) -> str:
    """Run a read-only SQL SELECT. Schema: employees(id, name, department, salary).
    Prefer aggregates (COUNT, AVG, GROUP BY); large result sets are truncated."""
    if not sql.strip().lower().startswith("select"):
        return "Error: only SELECT queries are allowed."

    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute("SET statement_timeout = '5s'")  # ধীর query বন্ধ করে দেয়
        cur.execute(sql)
        rows = cur.fetchmany(MAX_ROWS + 1)           # শুধু যতটুকু দরকার ততটুকু আনে
        cols = [d[0] for d in cur.description]
        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]
        note = f"\n(truncated to {MAX_ROWS} rows)" if truncated else ""
        return f"columns={cols}\nrows={rows}{note}"
    except Exception as e:
        return f"SQL error: {e}"
    finally:
        conn.close()
```

আর `init_db()`-তে একবার index যোগ করুন (যাতে filter/group-by মিলিয়ন row-তেও দ্রুত হয়):

```python
cur.execute("CREATE INDEX IF NOT EXISTS idx_emp_department ON employees(department)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_emp_salary ON employees(salary)")
```

### আরও বড় হলে (পুরো ছবি)

| বিষয় | এখন যা আছে | মিলিয়ন row-এর জন্য |
|---|---|---|
| Result সাইজ | `fetchall()` (সব row) | `fetchmany(LIMIT)` + cap |
| LLM-কে যা পাঠায় | raw row | শুধু ছোট aggregate/summary |
| Connection | প্রতি request-এ খোলা/বন্ধ | connection pool (`psycopg2.pool` বা SQLAlchemy) |
| ধীর query | কোনো limit নেই | `statement_timeout` |
| Filter speed | full scan | index |

সবচেয়ে গুরুত্বপূর্ণ চিন্তার পরিবর্তন: **ভারী কাজটা database করবে (count, average, group), আর শুধু ছোট উত্তরটা LLM-এর কাছে যাবে।** LLM ভালো *SQL লিখতে* — লক্ষ লক্ষ row নিজে *process করতে* নয়।

---

কোনো নির্দিষ্ট অংশ নিয়ে আরও বিস্তারিত জানতে চাইলে বলুন।
