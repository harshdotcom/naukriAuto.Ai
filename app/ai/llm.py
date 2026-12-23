"""Groq chat model factory with an on-disk response cache."""

from app.core import settings
from app.core.paths import LLM_CACHE_PATH
from app.database import connection as db


def _build_cache(sqlite_cache_cls):
    """Postgres-backed cache when NEONDB is set, else the local SQLite file.

    Postgres uses the MD5-keyed table: the plain cache puts the full prompt (up to ~10 KB here) in its
    primary key, which exceeds Postgres's ~2.7 KB index-row limit.
    """
    if db.is_postgres():
        from langchain_community.cache import SQLAlchemyMd5Cache
        from sqlalchemy import create_engine

        engine = create_engine(
            db.sqlalchemy_url(), pool_pre_ping=True, pool_recycle=240, connect_args=db.PG_CONNECT_KWARGS
        )
        return SQLAlchemyMd5Cache(engine=engine)
    return sqlite_cache_cls(database_path=str(LLM_CACHE_PATH))


def init_llm():
    """Return a ready ChatGroq client, or ``None`` if the AI engine can't start."""
    settings.reload()
    if not settings.is_set("GROQ_API_KEY"):
        print("⚠️ AI Initialization Error: GROQ_API_KEY is not set (Settings → AI engine).")
        return None
    try:
        from langchain_community.cache import SQLiteCache
        from langchain_core.globals import set_llm_cache
        from langchain_groq import ChatGroq

        llm = ChatGroq(model=settings.get_str("GROQ_MODEL"), temperature=0.3)
        set_llm_cache(_build_cache(SQLiteCache))
        print(f"✅ AutoAI: AI engine online ({settings.get_str('GROQ_MODEL')}) with response cache.")
        return llm
    except Exception as e:
        print(f"⚠️ AI Initialization Error: {e}")
        return None
