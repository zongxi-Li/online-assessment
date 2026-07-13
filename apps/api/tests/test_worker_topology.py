from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[3]


def _compose_services() -> dict:
    with (ROOT / "docker-compose.yml").open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)["services"]


def test_compose_uses_dedicated_workers_without_generic_worker():
    services = _compose_services()

    assert "worker" not in services
    assert "document-worker" in services
    assert "layout-worker" in services
    assert "profiles" not in services["document-worker"]
    assert "profiles" not in services["layout-worker"]


def test_compose_worker_queues_are_not_shared():
    services = _compose_services()
    document_command = services["document-worker"]["command"]
    layout_command = services["layout-worker"]["command"]

    assert "-Q document" in document_command
    assert "-Q layout" in layout_command
    assert "document,layout" not in document_command
    assert "document,layout" not in layout_command
    assert "-n document-worker@%h" in document_command
    assert "-n layout-worker@%h" in layout_command
