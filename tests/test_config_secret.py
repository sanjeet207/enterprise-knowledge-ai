import importlib

import pytest

from app import config


def test_the_placeholder_secret_from_env_example_is_refused(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "change-me-to-a-random-string-of-at-least-32-characters")
    with pytest.raises(RuntimeError, match="placeholder"):
        importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)
