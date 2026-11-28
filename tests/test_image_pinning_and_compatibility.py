import re
import importlib.metadata
from pathlib import Path
import pytest
from qdrant_client import QdrantClient
import redis
from app.core.config import settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_compose_yaml_images_are_pinned_no_latest():
    compose_path = REPO_ROOT / "compose.yaml"
    assert compose_path.exists(), "compose.yaml must exist"
    content = compose_path.read_text(encoding="utf-8")

    # Qdrant check
    qdrant_match = re.search(r'image:\s*(?:docker\.io/)?qdrant/qdrant:(\S+)', content)
    assert qdrant_match, "Qdrant image specification not found in compose.yaml"
    qdrant_tag = qdrant_match.group(1)
    assert qdrant_tag != "latest", "Qdrant image must not use :latest"
    assert re.match(r'^v?\d+\.\d+\.\d+', qdrant_tag), f"Qdrant tag must be pinned to semver: {qdrant_tag}"

    # Redis check
    redis_match = re.search(r'image:\s*(?:docker\.io/(?:library/)?)?redis:(\S+)', content)
    assert redis_match, "Redis image specification not found in compose.yaml"
    redis_tag = redis_match.group(1)
    assert redis_tag != "latest", "Redis image must not use :latest"
    assert re.match(r'^\d+\.\d+(\.\d+)?', redis_tag), f"Redis tag must be pinned: {redis_tag}"

    # General check: no other service image uses :latest
    for line in content.splitlines():
        line_clean = line.strip()
        if line_clean.startswith("image:"):
            assert not line_clean.endswith(":latest"), f"Found unpinned :latest in compose.yaml: {line_clean}"


def test_containerfile_uv_is_pinned_no_latest():
    containerfile_path = REPO_ROOT / "Containerfile"
    assert containerfile_path.exists(), "Containerfile must exist"
    content = containerfile_path.read_text(encoding="utf-8")

    uv_match = re.search(r'--from=ghcr\.io/astral-sh/uv:(\S+)', content)
    assert uv_match, "uv image not found in Containerfile"
    uv_tag = uv_match.group(1)
    assert uv_tag != "latest", "uv image must not use :latest"
    assert re.match(r'^\d+\.\d+\.\d+', uv_tag), f"uv tag must be pinned to semver: {uv_tag}"

    for line in content.splitlines():
        line_clean = line.strip()
        if "FROM " in line_clean or "--from=" in line_clean:
            assert ":latest" not in line_clean, f"Found :latest in Containerfile: {line_clean}"


def test_qdrant_client_compatibility_with_compose_image():
    compose_path = REPO_ROOT / "compose.yaml"
    content = compose_path.read_text(encoding="utf-8")
    qdrant_match = re.search(r'image:\s*(?:docker\.io/)?qdrant/qdrant:v?(\d+\.\d+)', content)
    assert qdrant_match, "Qdrant version could not be parsed from compose.yaml"
    compose_qdrant_major_minor = qdrant_match.group(1)

    req_path = REPO_ROOT / "requirements.txt"
    req_content = req_path.read_text(encoding="utf-8")
    req_match = re.search(r'qdrant-client==(\d+\.\d+)', req_content)
    assert req_match, "qdrant-client version could not be parsed from requirements.txt"
    req_qdrant_major_minor = req_match.group(1)

    assert compose_qdrant_major_minor == req_qdrant_major_minor, (
        f"qdrant-client in requirements.txt ({req_qdrant_major_minor}) must be compatible with "
        f"compose.yaml Qdrant image ({compose_qdrant_major_minor})"
    )

    installed_version = importlib.metadata.version("qdrant-client")
    assert installed_version.startswith(req_qdrant_major_minor), (
        f"Installed qdrant-client ({installed_version}) does not match requirements ({req_qdrant_major_minor})"
    )


def test_live_qdrant_and_redis_services():
    # Verify live Qdrant connectivity and version
    client = QdrantClient(url=settings.QDRANT_URL, timeout=5)
    collections = client.get_collections()
    assert collections is not None
    assert any(c.name == settings.QDRANT_COLLECTION for c in collections.collections)

    # Verify live Redis connectivity
    r = redis.Redis.from_url(settings.REDIS_URL or "redis://localhost:6379/0", decode_responses=True)
    assert r.ping() is True
