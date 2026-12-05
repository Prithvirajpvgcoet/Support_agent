import os

from support import config


def test_env_loads_literal_values_and_preserves_shell(monkeypatch):
    monkeypatch.setattr(type(config.ENV_FILE), 'read_text', lambda *a, **k:
        '# comment\nLLM_API_KEY="fake#test=value"\nLLM_MODEL=file-model\nPATH=bad\n')
    monkeypatch.delenv('LLM_API_KEY', raising=False)
    monkeypatch.setenv('LLM_MODEL', 'shell-model')
    previous_path = os.environ.get('PATH')
    config.load_env()
    assert os.environ['LLM_API_KEY'] == 'fake#test=value'
    assert os.environ['LLM_MODEL'] == 'shell-model'
    assert os.environ.get('PATH') == previous_path


def test_missing_env_is_optional(monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError()
    monkeypatch.setattr(type(config.ENV_FILE), 'read_text', missing)
    config.load_env()
