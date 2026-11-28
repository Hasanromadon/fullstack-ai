import pytest
import asyncio
from pathlib import Path
from app.main import app

async def execute_raw_asgi_request(path: str):
    """Memanggil aplikasi FastAPI/ASGI secara langsung dengan raw path tanpa normalisasi client HTTP."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii", errors="ignore"),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    body_chunks = []
    status_code = None
    request_sent = False
    disconnect_event = asyncio.Event()

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await disconnect_event.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                disconnect_event.set()

    await app(scope, receive, send)
    raw_body = b"".join(body_chunks)
    return status_code, raw_body.decode("utf-8", errors="ignore")


@pytest.mark.asyncio
async def test_spa_path_traversal_must_not_leak_config():
    """Kasus 1: Raw path /../../app/core/config.py tidak boleh bocor."""
    status, body = await execute_raw_asgi_request("/../../app/core/config.py")
    assert status == 200
    assert "class Settings" not in body, "CRITICAL: config.py bocor via raw ASGI path traversal!"
    assert "PROJECT_NAME" not in body
    assert "Local RAG ID" in body  # Fallback ke index.html


@pytest.mark.asyncio
async def test_spa_path_traversal_must_not_leak_package_json():
    """Kasus 2: Raw path /../package.json tidak boleh bocor."""
    status, body = await execute_raw_asgi_request("/../package.json")
    assert status == 200
    assert '"dependencies"' not in body, "CRITICAL: package.json bocor via raw ASGI path traversal!"
    assert "Local RAG ID" in body


@pytest.mark.asyncio
async def test_spa_path_traversal_must_not_leak_etc_hosts():
    """Kasus 3: Raw path //etc/hosts tidak boleh membocorkan file OS."""
    status, body = await execute_raw_asgi_request("//etc/hosts")
    assert status == 200
    assert "127.0.0.1" not in body or "Local RAG ID" in body
    assert "Local RAG ID" in body


@pytest.mark.asyncio
async def test_spa_path_traversal_must_not_leak_absolute_repo_path():
    """Kasus 4: Path absolut ke file di dalam repo tidak boleh bocor."""
    repo_file = Path(__file__).resolve().parent.parent / "app" / "core" / "config.py"
    status, body = await execute_raw_asgi_request("/" + str(repo_file))
    assert status == 200
    assert "class Settings" not in body, "CRITICAL: Absolute path traversal membocorkan file repo!"
    assert "Local RAG ID" in body


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "frontend" / "dist" / "favicon.svg").is_file(),
    reason="butuh build frontend (frontend/dist)",
)
@pytest.mark.asyncio
async def test_spa_favicon_svg_returns_200():
    """Kasus 5: File legal /favicon.svg tetap harus 200 dan mengembalikan konten SVG."""
    status, body = await execute_raw_asgi_request("/favicon.svg")
    assert status == 200
    assert "<svg" in body
