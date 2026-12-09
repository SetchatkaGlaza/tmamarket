"""Настройки из переменных окружения (.env).

Без ключей всё работает на двойниках: Telegram Bot API, S3 и Vision/LLM-модерация
поднимаются внутри того же процесса и говорят по тем же HTTP-протоколам, что и настоящие.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE = Path(__file__).resolve().parent.parent  # backend/

TWIN_BOT_TOKEN = "7000000001:TWIN-kruzhevo-demo-token-0000000000"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(BASE.parent / ".env", BASE / ".env"), extra="ignore")

    app_env: str = "dev"
    demo_mode: bool = True
    public_url: str = "http://localhost:8000"   # адрес, по которому Telegram откроет Mini App (HTTPS в проде)
    database_url: str = f"sqlite+aiosqlite:///{BASE / 'data' / 'app.db'}"
    data_dir: Path = BASE / "data"
    internal_url: str = "http://127.0.0.1:8000"  # адрес приложения для запросов к своим двойникам

    # --- Telegram ---
    bot_token: str = ""                 # пусто → двойник Bot API внутри приложения
    bot_username: str = "kruzhevo_board_bot"
    telegram_api_base: str = ""         # свой Bot API сервер; пусто → api.telegram.org (или двойник)
    moderator_ids: str = ""             # id модераторов через запятую (кнопки в боте, вход в админку)
    moderation_chat_id: int = 0         # чат модераторов; 0 → карточки уходят каждому модератору в личку
    init_data_ttl: int = 24 * 3600      # сколько живёт подпись initData

    # --- админка ---
    admin_token: str = ""               # пароль веб-админки; пусто в demo — вход кнопкой «демо-модератор»

    # --- S3 (Selectel, Yandex Object Storage, MinIO, AWS) ---
    s3_endpoint: str = ""               # пусто → двойник S3 по адресу {public_url}/twin/s3
    s3_region: str = "ru-1"
    s3_bucket: str = "kruzhevo"
    s3_access_key: str = "twin-access"
    s3_secret_key: str = "twin-secret"
    s3_public_url: str = ""             # откуда браузер берёт картинки; пусто → {endpoint}/{bucket}

    # --- LLM-модерация (OpenAI-совместимый API: Polza AI, OpenAI, DeepSeek…) ---
    llm_api_key: str = ""
    llm_base_url: str = "https://polza.ai/api/v1"
    llm_model: str = "openai/gpt-4o-mini"
    llm_timeout: float = 30

    # --- продвижение за Telegram Stars ---
    price_bump: int = 30         # ⭐ поднять наверх ленты
    price_highlight: int = 50    # ⭐ выделить цветом на 7 дней
    price_top: int = 100         # ⭐ закрепить в топе категории на 3 дня

    # --- правила ---
    max_photos: int = 8
    max_upload_mb: int = 12
    auto_publish_trusted: bool = True   # чистые объявления проверенных мастеров — без очереди
    trusted_after: int = 3              # столько одобренных объявлений без отказов → «проверенный»
    reports_to_hide: int = 3            # столько жалоб → объявление снимается на перепроверку
    subscriptions_every_min: int = 15

    @property
    def bot_is_twin(self) -> bool:
        return not self.bot_token

    @property
    def effective_bot_token(self) -> str:
        return self.bot_token or TWIN_BOT_TOKEN

    @property
    def effective_api_base(self) -> str:
        if self.telegram_api_base:
            return self.telegram_api_base.rstrip("/")
        if self.bot_is_twin:
            return self.internal_url + "/twin/tg"
        return "https://api.telegram.org"


    @property
    def s3_is_twin(self) -> bool:
        return not self.s3_endpoint

    @property
    def effective_s3_endpoint(self) -> str:
        return (self.s3_endpoint or self.internal_url + "/twin/s3").rstrip("/")

    @property
    def effective_s3_public(self) -> str:
        if self.s3_public_url:
            return self.s3_public_url.rstrip("/")
        if self.s3_is_twin:
            return f"/twin/s3/{self.s3_bucket}"
        return f"{self.effective_s3_endpoint}/{self.s3_bucket}"

    @property
    def llm_is_twin(self) -> bool:
        return not self.llm_api_key

    @property
    def effective_llm_base(self) -> str:
        return (self.internal_url + "/twin/llm/v1") if self.llm_is_twin else self.llm_base_url.rstrip("/")

    @property
    def moderators(self) -> set[int]:
        return {int(x) for x in self.moderator_ids.replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}

    @property
    def prices(self) -> dict[str, int]:
        return {"bump": self.price_bump, "highlight": self.price_highlight, "top": self.price_top}


@lru_cache
def get_settings() -> Settings:
    return Settings()
