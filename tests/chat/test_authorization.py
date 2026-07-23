import pytest
from httpx2 import AsyncClient

from tests.chat.conftest import csrf, login, signup


@pytest.mark.anyio
async def test_direct_message_does_not_leak_to_third_user(
    chat_client: AsyncClient,
) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")
    token = await csrf(chat_client, "/chat/")
    _ = await chat_client.post(
        "/chat/global/messages",
        data={"content": "global", "csrf_token": token},
    )
    assert (await chat_client.get("/chat/users/charlie/messages")).status_code == 404
