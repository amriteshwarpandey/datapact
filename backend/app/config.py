import base64

from pydantic import model_validator

from app.core.config import CoreSettings

DEV_VAULT_KEY = base64.b64encode(b"dev-only-vault-key-32-bytes-long").decode()


class Settings(CoreSettings):
    # Wraps the per-person data keys. 32 random bytes, base64.
    vault_key: str = DEV_VAULT_KEY

    public_url: str = "http://localhost:8000"
    web_url: str = "http://localhost:3000"
    access_token_seconds: int = 300
    code_seconds: int = 60
    refresh_token_days: int = 30
    # Revocation webhooks call URLs that developers enter. Leave this off on any shared server.
    allow_private_webhooks: bool = False

    @model_validator(mode="after")
    def _vault(self):
        if len(base64.b64decode(self.vault_key)) != 32:
            raise ValueError("VAULT_KEY must be 32 bytes in base64")
        if self.is_production and self.vault_key == DEV_VAULT_KEY:
            raise ValueError("VAULT_KEY must be set in production")
        return self


settings = Settings()
