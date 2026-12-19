"""Groq chat model factory with an on-disk response cache."""

from app.core import settings
from app.core.paths import LLM_CACHE_PATH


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
        set_llm_cache(SQLiteCache(database_path=str(LLM_CACHE_PATH)))
        print(f"✅ AutoAI: AI engine online ({settings.get_str('GROQ_MODEL')}) with response cache.")
        return llm
    except Exception as e:
        print(f"⚠️ AI Initialization Error: {e}")
        return None
