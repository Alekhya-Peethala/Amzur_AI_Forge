"""LangChain chains for natural-language-to-SQL: generation and answer formatting."""

from pathlib import Path

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from app.ai.llm import llm

_prompts_dir = Path(__file__).resolve().parent.parent / "prompts"

# --- SQL generation chain ---
_sql_gen_template = (_prompts_dir / "sql_generate.txt").read_text()

sql_generate_prompt = ChatPromptTemplate.from_messages([
    ("system", _sql_gen_template),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{human_input}"),
])

sql_generate_chain = sql_generate_prompt | llm | StrOutputParser()

# --- SQL answer chain ---
_sql_ans_template = (_prompts_dir / "sql_answer.txt").read_text()

sql_answer_prompt = ChatPromptTemplate.from_messages([
    ("system", _sql_ans_template),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{human_input}"),
])

sql_answer_chain = sql_answer_prompt | llm | StrOutputParser()
