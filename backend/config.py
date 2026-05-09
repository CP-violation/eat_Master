from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    mysql_host: str = Field(default="127.0.0.1", alias="MYSQL_HOST")
    mysql_port: int = Field(default=3306, alias="MYSQL_PORT")
    mysql_user: str = Field(default="root", alias="MYSQL_USER")
    mysql_password: str = Field(default="", alias="MYSQL_PASSWORD")
    mysql_db: str = Field(default="eat_master", alias="MYSQL_DB")

    llm_model_name: str = Field(default="qwen2.5:3b", alias="LLM_MODEL_NAME")
    embedding_model_name: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        alias="EMBEDDING_MODEL_NAME",
    )
    retrieval_mode: str = Field(default="sql", alias="RETRIEVAL_MODE")
    retrieval_candidate_pool: int = Field(default=60, alias="RETRIEVAL_CANDIDATE_POOL")
    cross_encoder_mode: str = Field(default="off", alias="CROSS_ENCODER_MODE")
    cross_encoder_model_name: str = Field(
        default="cross-encoder/ms-marco-MiniLM-L-6-v2",
        alias="CROSS_ENCODER_MODEL_NAME",
    )
    cross_encoder_weight: float = Field(default=1.2, alias="CROSS_ENCODER_WEIGHT")

    ollama_base_url: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_BASE_URL")
    ollama_timeout: int = Field(default=60, alias="OLLAMA_TIMEOUT")
    ranker_mode: str = Field(default="rule", alias="RANKER_MODE")
    ranker_model_path: str = Field(
        default="training/artifacts/gru_ranker.pt",
        alias="RANKER_MODEL_PATH",
    )
    ranker_vocab_path: str = Field(
        default="training/artifacts/gru_ranker_vocab.json",
        alias="RANKER_VOCAB_PATH",
    )

    app_env: str = Field(default="dev", alias="APP_ENV")
    debug: bool = Field(default=True, alias="DEBUG")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_db}?charset=utf8"
        )

    @field_validator("debug", mode="before")
    @classmethod
    def normalize_debug(cls, value):
        if isinstance(value, bool):
            return value
        if value is None:
            return True

        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on", "debug", "dev"}:
            return True
        if text in {"0", "false", "no", "off", "release", "prod", "production"}:
            return False
        return True


settings = Settings()





