import html

import pytest
from httpx2 import AsyncClient

from tests.chat.conftest import csrf, login, signup


@pytest.mark.anyio
async def test_authenticated_global_send_and_read(chat_client: AsyncClient) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")
    response = await chat_client.get("/chat/")
    assert response.status_code == 200
    token = await csrf(chat_client, "/chat/")
    sent = await chat_client.post(
        "/chat/global/messages",
        data={"content": "hello world", "csrf_token": token},
    )
    assert sent.status_code == 303
    fragment = await chat_client.get("/chat/global/messages")
    assert fragment.status_code == 200
    assert "hello world" in fragment.text


@pytest.mark.anyio
async def test_global_intro_keeps_new_message_phrase_together(
    chat_client: AsyncClient,
) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")

    response = await chat_client.get("/chat/")

    assert response.status_code == 200
    assert "새\u00a0메시지는" in html.unescape(response.text)


@pytest.mark.anyio
async def test_global_requires_authentication(chat_client: AsyncClient) -> None:
    assert (await chat_client.get("/chat/")).status_code == 401
    assert (await chat_client.get("/chat/global/messages")).status_code == 401
