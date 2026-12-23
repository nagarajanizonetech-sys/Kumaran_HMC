import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from tests.test_patients_and_queue import _make_user_and_token


@pytest.mark.asyncio
async def test_websocket_auth_and_ping_pong(client, db_session):
    token = await _make_user_and_token(client, db_session, role="reception")

    # Unauthenticated connection closed with 4401
    sync_client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with sync_client.websocket_connect("/api/v1/ws") as ws:
            ws.send_text("ping")
            ws.receive_text()
    assert exc_info.value.code == 4401

    # Authenticated with ?token=
    with sync_client.websocket_connect(f"/api/v1/ws?token={token}") as ws:
        ws.send_text("ping")
        assert ws.receive_text() == "pong"
