"""Spreadsheet query agent: LangChain Pandas DataFrame agent backed by Gemini via LiteLLM."""

import logging
import signal
from typing import Any

import pandas as pd
from langchain_experimental.agents.agent_toolkits import create_pandas_dataframe_agent

from app.ai.llm import llm

logger = logging.getLogger(__name__)

# Maximum execution time for agent queries (seconds)
AGENT_TIMEOUT = 60


class _TimeoutError(Exception):
    pass


def _timeout_handler(signum: int, frame: Any) -> None:
    raise _TimeoutError("Query timed out.")


def run_spreadsheet_query(df: pd.DataFrame, question: str) -> dict:
    """Run a natural-language question against a DataFrame using the Pandas agent.

    Returns dict with keys: answer, intermediate_steps (optional).
    Raises ValueError for bad questions, RuntimeError for agent failures.
    """
    if df.empty:
        raise ValueError("No data loaded. Upload a file or load a Google Sheet first.")

    if not question.strip():
        raise ValueError("Question cannot be empty.")

    agent = create_pandas_dataframe_agent(
        llm=llm,
        df=df,
        verbose=True,
        allow_dangerous_code=True,
        return_intermediate_steps=True,
        agent_executor_kwargs={"handle_parsing_errors": True},
    )

    try:
        result = agent.invoke({"input": question})
    except _TimeoutError:
        raise RuntimeError("Query timed out. Try a simpler question.")
    except Exception as e:
        error_msg = str(e)
        if "Could not parse" in error_msg or "parsing" in error_msg.lower():
            raise RuntimeError(
                f"The AI could not process this question. Try rephrasing: {error_msg}"
            ) from e
        raise RuntimeError(f"Agent error: {error_msg}") from e

    answer = result.get("output", "No answer generated.")
    steps = result.get("intermediate_steps", [])

    # Extract Python code from intermediate steps for transparency
    code_snippets = []
    for step in steps:
        if hasattr(step, '__len__') and len(step) >= 2:
            action = step[0]
            if hasattr(action, 'tool_input'):
                code_snippets.append(str(action.tool_input))

    logger.info("Spreadsheet query: '%s' → %d chars answer", question[:80], len(answer))

    return {
        "answer": answer,
        "code": code_snippets[-1] if code_snippets else None,
    }
