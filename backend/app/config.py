from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "amzur-ai-chat"
    ENVIRONMENT: str = "development"

    # LiteLLM
    LITELLM_PROXY_URL: str
    LITELLM_API_KEY: str
    LLM_MODEL: str = "gemini/gemini-2.5-flash"
    IMAGE_GEN_MODEL: str = "gemini/imagen-4.0-fast-generate-001"
    LITELLM_EMBEDDING_MODEL: str = "text-embedding-3-large"

    # Database
    DATABASE_URL: str

    # Supabase Storage
    SUPABASE_URL: Optional[str] = None
    SUPABASE_KEY: Optional[str] = None
    SUPABASE_BUCKET: str = "Uploads"

    # Auth
    SECRET_KEY: str = "change-me-in-production"
    JWT_EXPIRE_MINUTES: int = 480
    ALLOWED_DOMAINS: str = "amzur.com,stackyon.com"

    # Google OAuth
    GOOGLE_CLIENT_ID: Optional[str] = None
    GOOGLE_CLIENT_SECRET: Optional[str] = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/auth/google/callback"

    # File uploads
    MAX_UPLOAD_MB: int = 20
    UPLOAD_DIR: str = "./uploads"

    # ChromaDB
    CHROMA_PERSIST_DIR: str = "./chroma_db"

    # RAG
    RAG_CHUNK_SIZE: int = 1000
    RAG_CHUNK_OVERLAP: int = 200
    RAG_TOP_K: int = 5

    # MySQL (for natural-language-to-SQL)
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = "Test$123"
    MYSQL_DATABASE: str = "orderdb"
    MYSQL_SSL_MODE: str = "REQUIRED"
    MYSQL_QUERY_TIMEOUT: int = 30
    MYSQL_MAX_ROWS: int = 500

    # Google Sheets service account (JSON string or file path)
    GOOGLE_SERVICE_ACCOUNT_JSON: Optional[str] = None
    GOOGLE_SERVICE_ACCOUNT_JSON_FILE: Optional[str] = None

    # Research Digest Agent
    RESEARCH_MAX_ITERATIONS: int = 3
    RESEARCH_TIMEOUT_SECONDS: int = 300
    RESEARCH_MAX_PAPERS_PER_QUERY: int = 20
    RESEARCH_RATE_LIMIT_PER_HOUR: int = 5

    # MCP arXiv Server
    MCP_ARXIV_TRANSPORT: str = "stdio"
    MCP_ARXIV_COMMAND: str = "python"
    MCP_ARXIV_ARGS: list[str] = ["-m", "mcp_servers.arxiv_server"]
    MCP_ARXIV_HOST: str = "localhost"
    MCP_ARXIV_PORT: int = 8100

    # n8n Sidecar Automation
    N8N_WEBHOOK_URL: str = "https://alekhya-peethala.app.n8n.cloud/webhook-test/ticket-triage"
    N8N_STATUS_WEBHOOK_URL: str = "https://alekhya-peethala.app.n8n.cloud/webhook/ticket-status-notifier"
    N8N_API_KEY: str = ""
    N8N_TIMEOUT_SECONDS: int = 30
    TICKET_RATE_LIMIT_PER_HOUR: int = 10

    class Config:
        env_file = ".env"
        extra = "ignore"

    @property
    def async_database_url(self) -> str:
        url = self.DATABASE_URL
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url


settings = Settings()
