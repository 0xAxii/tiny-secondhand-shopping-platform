import pytest
from httpx2 import AsyncClient

from tests.chat.conftest import csrf, login, signup


@pytest.mark.anyio
async def test_message_text_is_escaped(chat_client: AsyncClient) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")
    token = await csrf(chat_client, "/chat/")
    payload = (
        "<img src=x onerror=window.chatPwned=1><script>window.chatPwned=1</script>"
    )
    _ = await chat_client.post(
        "/chat/global/messages",
        data={"content": payload, "csrf_token": token},
    )
    fragment = await chat_client.get("/chat/global/messages")
    assert "&lt;img" in fragment.text
    assert "<script>window.chatPwned" not in fragment.text
