from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "抖音达人建联工具"
    database_url: str = "sqlite:///./dev.db"
    scrapfly_api_key: str | None = None
    scrapfly_daily_budget: int = 10000
    scrapfly_fetch_video_meta: bool = False
    scrapfly_profile_delay_seconds: float = 0.5
    scrapfly_video_delay_seconds: float = 0.5
    douyin_browser_user_data_dir: str | None = None
    douyin_edge_profile: str = "Default"
    douyin_allow_chromium_fallback: bool = False
    feishu_app_id: str | None = None
    feishu_app_secret: str | None = None
    feishu_bitable_target_url: str | None = None
    feishu_bitable_app_token: str | None = None
    feishu_bitable_table_id: str | None = None
    feishu_bitable_view_id: str | None = None
    feishu_bitable_sync_enabled: bool = False
    feishu_bitable_replace: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
