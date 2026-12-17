import json
from unittest.mock import Mock, patch

import pytest

from turso_db import TursoClient


def make_client():
    return TursoClient("libsql://example.turso.io", "test-token")


def test_pipeline_sends_write_only_once_after_network_failure():
    client = make_client()
    with patch("turso_db.urllib.request.urlopen", side_effect=TimeoutError("response lost")) as send:
        with pytest.raises(TimeoutError):
            client.execute("INSERT INTO events(value) VALUES(?)", ("x",))
    assert send.call_count == 1


def test_pipeline_rejects_incomplete_response():
    client = make_client()
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = json.dumps({"results": []}).encode()
    with patch("turso_db.urllib.request.urlopen", return_value=response):
        with pytest.raises(RuntimeError, match="Réponse Turso incomplète"):
            client.execute("INSERT INTO events(value) VALUES(?)", ("x",))
