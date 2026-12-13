"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized runtime settings for TechLive Store."""

    app_name: str = "TechLive Store"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    base_url: str = "http://127.0.0.1:8000"
    secret_key: str = "dev-only-secret-key-change-in-env"

    database_url: str = "postgresql+psycopg://postgres:123456@localhost:5432/techlive_db"

    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    cookie_name: str = "access_token"
    cookie_secure: bool = False

    # VNPay Sandbox
    vnpay_tmn_code: str = "DEMO_TMN_CODE"
    vnpay_hash_secret: str = "DEMO_HASH_SECRET"
    vnpay_payment_url: str = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    vnpay_return_url: str = "http://127.0.0.1:8000/api/payments/vnpay/return"

    # VietQR Dynamic
    vietqr_bank_id: str = "MB"
    vietqr_account_no: str = "0000000000"
    vietqr_account_name: str = "TECHLIVE STORE"

    # SMTP Email Reminders
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
