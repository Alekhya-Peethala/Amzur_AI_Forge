from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.config import settings

engine = create_async_engine(
    settings.async_database_url,
    echo=False,
    pool_pre_ping=True,
    pool_timeout=30,
    pool_size=5,
    max_overflow=10,
    connect_args={
        "timeout": 30,          # connection timeout (seconds)
        "command_timeout": 60,   # per-statement timeout (seconds)
    },
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncSession:
    async with async_session() as session:
        yield session
