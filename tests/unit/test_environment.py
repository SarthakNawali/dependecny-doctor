"""Smoke tests for the local development environment."""

import git
import networkx as nx
import pytest
import tree_sitter_typescript
from fastapi import FastAPI
from pydantic import ValidationError
from tree_sitter import Language, Parser

from backend.config import Settings


def test_backend_dependencies(tmp_path):
    assert git.Repo.init(tmp_path).working_tree_dir == str(tmp_path)
    parser = Parser(Language(tree_sitter_typescript.language_typescript()))
    tree = parser.parse(b"export const count: number = 1;")
    assert not tree.root_node.has_error
    assert nx.DiGraph().is_directed()
    assert FastAPI(title="Dependency Doctor").title == "Dependency Doctor"


def test_local_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_ENABLED", raising=False)
    monkeypatch.delenv("BACKEND_PORT", raising=False)
    env = tmp_path / ".env"
    env.write_text("BACKEND_PORT=8010\nCLOUD_API_PORT=8001\n", encoding="utf-8")
    settings = Settings(_env_file=env)
    assert settings.AI_ENABLED is False
    assert settings.BACKEND_PORT == 8010

    monkeypatch.setenv("BACKEND_PORT", "65536")
    with pytest.raises(ValidationError, match="BACKEND_PORT"):
        Settings(_env_file=env)
