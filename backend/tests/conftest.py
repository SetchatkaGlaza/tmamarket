"""Общие фикстуры. Живые тесты поднимают отдельный uvicorn на свободном порту с временной базой.

PostgreSQL: TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost/empty_db python -m pytest
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def server():
    """Приложение целиком: двойники Telegram/S3/LLM + демо-данные. Возвращает base_url."""
    tmp = Path(tempfile.mkdtemp(prefix="kruzhevo-test-"))
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "PYTHONPATH": str(BACKEND), "DEMO_MODE": "true", "DATA_DIR": str(tmp),
           "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp / 'test.db'}", "PUBLIC_URL": base, "INTERNAL_URL": base,
           "BOT_TOKEN": "", "S3_ENDPOINT": "", "LLM_API_KEY": "", "ADMIN_TOKEN": ""}
    log = open(tmp / "server.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                         cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(240):
            try:
                if httpx.get(base + "/api/health", timeout=2).json().get("seed") == "done":
                    break
            except (httpx.HTTPError, ValueError):
                pass
            if p.poll() is not None:
                break
            time.sleep(0.5)
        else:
            pytest.fail("сервер не поднялся: " + (tmp / "server.log").read_text()[-2000:])
        if p.poll() is not None:
            pytest.fail("сервер упал: " + (tmp / "server.log").read_text()[-2000:])
        yield base
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        log.close()


@pytest.fixture(scope="session")
def client(server):
    with httpx.Client(base_url=server, timeout=30) as c:
        yield c


@pytest.fixture(scope="session")
def tma(client):
    """Заголовок Authorization с initData, подписанной демо-ботом, для персонажа эмулятора."""
    def make(uid: int) -> dict:
        d = client.get("/twin/tg/_emu/initdata", params={"user_id": uid}).json()["init_data"]
        return {"Authorization": f"tma {d}"}
    return make
