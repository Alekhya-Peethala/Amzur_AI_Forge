from pathlib import Path

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from app.ai.llm import llm

_prompt_path = Path(__file__).resolve().parent.parent / "prompts" / "chat.txt"
_system_template = _prompt_path.read_text()

prompt = ChatPromptTemplate.from_messages([
    ("system", _system_template),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{human_input}"),
])

chat_chain = prompt | llm | StrOutputParser()
