import sys
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch, request):
    """Ordinary tests never use a developer's configured model or spend API quota."""
    if request.node.get_closest_marker('llm') is None:
        monkeypatch.setenv('SUPPORT_LLM_ENABLED', '0')
