"""应用配置，从环境变量 / .env 读取。"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（backend/），.env 位于 backend/.env
BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 数据库（PostgreSQL 18）
    database_url: str = "postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/quoting"

    # JWT
    secret_key: str = "dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    # 文件存储（内网，禁止映射为可执行目录）
    storage_root: str = "./storage"

    # 图纸上传临时中转目录（cpolar 公网穿透上传后，图纸先落到本机该目录供解析器读取；
    # 解析后文件保留不自动删除，便于排查/复用）。默认用桌面 temp 目录。
    temp_dir: str = "C:/Users/Administrator/Desktop/temp"

    # AI（OpenAI 兼容接口；默认对接火山方舟豆包大模型）
    #   AI_PROVIDER=mock 时为占位实现；openai_compatible 时调用真实模型
    ai_provider: str = "mock"
    ai_api_base: str = ""          # 例如 https://ark.cn-beijing.volces.com/api/v3
    ai_api_key: str = ""
    ai_model_name: str = ""        # 例如 doubao-seed-2-2-turbo-261215
    ai_timeout_s: float = 90.0
    ai_temperature: float = 0.1
    ai_max_tokens: int = 2048
    rag_vector_store: str = "mock"

    # PDF / OCR
    ocr_dpi: int = 200
    pdf_ocr_min_chars: int = 5           # 文字层少于该字符数时走 OCR
    ocr_enabled: bool = True

    # DWG / ODA（商业授权 SDK，安装后配置转换器路径）
    # 例如：C:/Program Files/ODA/ODAFileConverter 25.4.0/ODAFileConverter.exe
    oda_converter_path: str = ""
    oda_output_version: str = "ACAD2018"  # 目标 DXF 版本

    @property
    def upload_dir(self) -> Path:
        return Path(self.storage_root) / "drawings"

    @property
    def preview_dir(self) -> Path:
        return Path(self.storage_root) / "previews"

    @property
    def temp_dir_path(self) -> Path:
        """图纸上传中转目录的 Path 对象（自动创建）。"""
        p = Path(self.temp_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
