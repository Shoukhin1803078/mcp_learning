FROM python:3.12-slim

# Don't write .pyc files; flush stdout/stderr immediately (nice for logs).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install deps first so Docker can cache this layer.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code.
COPY app.py ./
COPY mcp_server ./mcp_server

# app.py launches the two MCP servers as subprocesses over stdio.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
