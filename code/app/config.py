import os
from pathlib import Path

# 国内 HuggingFace 镜像，必须在 fastembed 导入前设置
os.environ.setdefault("HF_ENDPOINT", os.getenv("HF_ENDPOINT", "https://hf-mirror.com"))

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings:
    data_dir: Path = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data")))
    debug: bool = os.getenv("DEBUG", "false").lower() == "true"

    # DeepSeek LLM 配置
    llm_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
    llm_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    llm_model: str = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
    llm_max_tokens: int = int(os.getenv("DEEPSEEK_MAX_TOKENS", "4096"))
    llm_temperature: float = float(os.getenv("DEEPSEEK_TEMPERATURE", "0.1"))


settings = Settings()
