import pytest
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.main import create_app
from app.settings import Environment, Settings

pytestmark = pytest.mark.anyio


async def test_production_defaults_to_secure_cookie_and_rejects_unknown_host() -> None:
    settings = Settings(
        environment=Environment.PRODUCTION,
        secret_key=SecretStr("task11-production-secret-that-is-not-default"),
        database_url="postgresql+asyncpg://user:pass@db.example/app",
        allowed_hosts=("market.example",),
    )
    application = create_app(settings)
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="https://market.example",
    ) as client:
        accepted = await client.get("/login")
        rejected = await client.get(
            "/login",
            headers={"host": "attacker.example"},
        )

    assert accepted.status_code == 200
    assert "secure" in accepted.headers["set-cookie"].casefold()
    assert rejected.status_code == 400
    assert rejected.headers["x-frame-options"] == "DENY"
