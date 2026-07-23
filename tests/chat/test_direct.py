import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient

from tests.chat.conftest import csrf, login, signup


def client_for(application: FastAPI, port: int) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=application, client=("127.0.0.1", port)),
        base_url="http://test",
        follow_redirects=False,
    )


@pytest.mark.anyio
async def test_direct_message_requires_two_participants(
    chat_client: AsyncClient,
) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")
    assert (await chat_client.get("/chat/with/alice")).status_code == 400
    assert (await chat_client.get("/chat/with/nope")).status_code == 404


@pytest.mark.anyio
async def test_message_boundaries_and_csrf(chat_client: AsyncClient) -> None:
    await signup(chat_client, "alice")
    await login(chat_client, "alice")
    token = await csrf(chat_client, "/chat/")
    assert (
        await chat_client.post(
            "/chat/global/messages",
            data={"content": "", "csrf_token": token},
        )
    ).status_code == 422
    assert (
        await chat_client.post(
            "/chat/global/messages",
            data={"content": "x"},
        )
    ).status_code == 403


@pytest.mark.anyio
async def test_direct_send_read_and_third_party_denial(
    chat_app: FastAPI,
) -> None:
    async with (
        client_for(chat_app, 50002) as alice,
        client_for(chat_app, 50003) as bob,
        client_for(chat_app, 50004) as charlie,
    ):
        await signup(alice, "alice")
        await signup(bob, "bob")
        await signup(charlie, "charlie")
        await login(alice, "alice")
        await login(bob, "bob")
        await login(charlie, "charlie")
        token = await csrf(alice, "/chat/with/bob")
        sent = await alice.post(
            "/chat/with/bob/messages",
            data={"content": "alice-to-bob", "csrf_token": token},
        )
        assert sent.status_code == 303
        alice_read = await alice.get("/chat/with/bob/messages")
        bob_read = await bob.get("/chat/with/alice/messages")
        charlie_read = await charlie.get("/chat/with/bob/messages")
    assert alice_read.status_code == 200
    assert bob_read.status_code == 200
    assert "alice-to-bob" in alice_read.text
    assert "alice-to-bob" in bob_read.text
    assert charlie_read.status_code == 404
    assert "alice-to-bob" not in charlie_read.text


@pytest.mark.anyio
async def test_direct_post_enforces_body_boundaries_authentication_and_csrf(
    chat_app: FastAPI,
) -> None:
    async with (
        client_for(chat_app, 50005) as anonymous,
        client_for(chat_app, 50006) as alice,
        client_for(chat_app, 50007) as bob,
    ):
        await signup(alice, "alice")
        await signup(bob, "bob")
        await login(alice, "alice")
        anonymous_post = await anonymous.post(
            "/chat/with/bob/messages",
            data={"content": "anonymous", "csrf_token": "missing"},
        )
        missing_csrf = await alice.post(
            "/chat/with/bob/messages",
            data={"content": "csrf-less"},
        )
        token = await csrf(alice, "/chat/with/bob")
        exactly_five_hundred = await alice.post(
            "/chat/with/bob/messages",
            data={"content": "x" * 500, "csrf_token": token},
        )
        too_long = await alice.post(
            "/chat/with/bob/messages",
            data={"content": "x" * 501, "csrf_token": token},
        )
    assert anonymous_post.status_code in {401, 403}
    assert missing_csrf.status_code == 403
    assert exactly_five_hundred.status_code == 303
    assert too_long.status_code == 422
