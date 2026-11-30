"""Settings, read from ``LEGACYLIFT_*`` environment variables or a ``.env`` file.

``main.create_app`` reads them once at startup. Real environment variables
override ``backend/.env``.

Example:
    >>> settings = Settings(_env_file=None, cors_origins="https://a.example, ,https://b.example")
    >>> settings.cors_origins
    ['https://a.example', 'https://b.example']
    >>> settings.all_cors_origins[-1]
    'https://b.example'
"""

from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Local Vite and the GitHub Pages frontend can always call the API.
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://aadituh.github.io",
]


class Settings(BaseSettings):
    """Backend settings. Each field reads the variable ``LEGACYLIFT_<FIELD NAME>``.

    Attributes:
        cors_origins: Extra browser origins allowed to call the API, comma-separated.
        data_dir: Folder where each project is saved as ``<id>.json`` when
            ``database_url`` is unset. ``None`` keeps projects in memory only.
        database_url: Neon connection string. When set, projects are stored in
            Postgres instead of ``data_dir``.
        max_projects: How many projects to keep; the oldest is deleted first.
        max_request_bytes: Largest request body accepted; bigger ones get 413.
        enable_runner: Let verify run COBOL and Python in the runner container.
            Off by default, so uploaded code never runs unless this is turned on.
        runner_url: The runner container's base URL.
        runner_token: Shared secret sent to the runner; must match its ``RUNNER_TOKEN``.
        token_secret: HMAC secret for login tokens. Never stored in the repo.
        token_ttl_seconds: How long a login token stays valid.
        require_login: When true, project routes require a login token.
        neon_auth_url: Neon Auth base URL. Project routes verify EdDSA bearer
            tokens against its JWKS and store ``sub`` as the project owner.
        gemini_api_key: Key for ``POST /api/projects/{id}/describe`` and
            ``POST /api/projects/{id}/ai-review``. Unset means those routes answer 400.
        gemini_timeout_seconds: How long one Gemini request may wait. Also used
            for one Groq or OpenRouter request.
        groq_api_key: Key for Groq chat completions. Unset leaves Groq out of
            auto routing. Never logged.
        openrouter_api_key: Key for OpenRouter chat completions. Unset leaves
            OpenRouter out of auto routing. Never logged.
    """

    model_config = SettingsConfigDict(env_prefix="LEGACYLIFT_", env_file=".env", extra="ignore")

    cors_origins: Annotated[list[str], NoDecode] = []
    data_dir: Path | None = Path("data/projects")  # relative to where uvicorn starts
    database_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("database_url", "DATABASE_URL", "LEGACYLIFT_DATABASE_URL"),
    )
    max_projects: int = 100
    max_request_bytes: int = 24_000_000  # 100 files x 200 KB, plus form overhead
    enable_runner: bool = False
    runner_url: str = "http://runner:8001"
    runner_token: str | None = None
    token_secret: str | None = None
    token_ttl_seconds: int = Field(default=86_400, gt=0)
    require_login: bool = False
    neon_auth_url: str = (
        "https://ep-jolly-tree-b5ygfgag.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth"
    )
    gemini_api_key: str | None = None
    gemini_timeout_seconds: float = Field(default=30, gt=0)
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        """Accept ``"https://a.example,https://b.example"`` as well as a list.

        Args:
            value: The raw setting.

        Returns:
            A list of origins without blanks, or ``value`` unchanged if it isn't text.
        """
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def all_cors_origins(self) -> list[str]:
        """Every origin the API allows.

        Returns:
            ``DEFAULT_CORS_ORIGINS`` followed by ``cors_origins``.
        """
        return [*DEFAULT_CORS_ORIGINS, *self.cors_origins]
