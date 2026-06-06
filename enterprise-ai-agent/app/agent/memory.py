from app.storage.redis_client import RedisClient
from app.utils.logger import get_logger

logger = get_logger(__name__)


class ConversationMemory:
    def __init__(self, redis: RedisClient, max_turns: int = 10):
        self.redis = redis
        self.max_turns = max_turns

    def get_history(self, session_id: str) -> list[dict]:
        return self.redis.get_session_history(session_id)

    def add_turn(self, session_id: str, user_message: str, assistant_message: str) -> None:
        history = self.get_history(session_id)
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": assistant_message})
        self.redis.set_session_history(session_id, history, self.max_turns)

    def get_messages_for_claude(self, session_id: str, current_query: str) -> list[dict]:
        history = self.get_history(session_id)

        # Enforce alternating roles — Anthropic API rejects consecutive same-role messages
        cleaned: list[dict] = []
        for msg in history:
            if cleaned and cleaned[-1]["role"] == msg["role"]:
                continue  # skip duplicate role
            cleaned.append(msg)

        # Must end on user role before we append current query
        if cleaned and cleaned[-1]["role"] == "user":
            cleaned = cleaned[:-1]

        cleaned.append({"role": "user", "content": current_query})
        return cleaned

    def clear_session(self, session_id: str) -> None:
        self.redis.set_session_history(session_id, [], self.max_turns)
        logger.info(f"Cleared session {session_id}")
