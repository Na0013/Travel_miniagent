import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass
class LLMConfig:
    """LLM 连接配置。"""
    api_key: str
    base_url: str
    model: str
    timeout: float = 60.0
    max_retries: int = 3

    @classmethod
    def load(cls) -> "LLMConfig":
        """从 .env 加载。"""
        load_dotenv()          # ← 读 .env 到 os.environ

        return cls(
            api_key=os.environ["DEEPSEEK_API_KEY"],      # ← 必填,没有就 KeyError
            base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        )