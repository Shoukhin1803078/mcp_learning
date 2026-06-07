"""Simple FastAPI app: connects to two MCP servers (database + search)
and lets an OpenAI agent answer questions using their tools."""

import os
import sys

from dotenv import load_dotenv
from fastapi import FastAPI
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from pydantic import BaseModel
import logging

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger("mcp_demo")

load_dotenv()
HERE = os.path.dirname(os.path.abspath(__file__))

# Two MCP servers, each launched over stdio.
mcp_client = MultiServerMCPClient(
    {
        "database": {
            "command": sys.executable,
            "args": [os.path.join(HERE, "mcp_server", "db_server.py")],
            "transport": "stdio",
            "env": dict(os.environ),  # Pass our env (DB creds, etc.) to the subprocess; MCP does not by default.
        },
        "search": {
            "command": sys.executable,
            "args": [os.path.join(HERE, "mcp_server", "search_server.py")],
            "transport": "stdio",
            "env": dict(os.environ),  # Pass our env (TAVILY_API_KEY) to the subprocess.
        },
    }
)

app = FastAPI(title="MCP demo")


class Query(BaseModel):
    question: str


@app.post("/ask")
async def ask(q: Query):
    tools = await mcp_client.get_tools()
    logger.info("LOADED TOOLS: %s", [t.name for t in tools])

    agent = create_agent(ChatOpenAI(model="gpt-4o-mini", temperature=0), tools)

    logger.info("QUESTION: %s", q.question)
    result = await agent.ainvoke({"messages": [{"role": "user", "content": q.question}]})

    # Walk through every step so we can see tool calls and their raw outputs.
    for msg in result["messages"]:
        for call in getattr(msg, "tool_calls", None) or []:
            logger.info("TOOL CALL -> %s args=%s", call["name"], call["args"])
        if msg.__class__.__name__ == "ToolMessage":
            logger.info("TOOL RESULT (%s) -> %s", msg.name, msg.content)

    final = result["messages"][-1].content
    logger.info("FINAL ANSWER: %s", final)
    return {"answer": final}
