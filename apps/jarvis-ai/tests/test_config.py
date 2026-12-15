import os
from unittest.mock import Mock

import pytest

import llm
from config import AI_ENV_KEYS, load_ai_settings


def test_root_ai_settings_load_without_unrelated_credentials(monkeypatch, tmp_path):
    for name in (*AI_ENV_KEYS, 'MCP_JARVIS_KNOWLEDGE_TOKEN', 'ZOHO_CLIQ_API_TOKEN', 'POSTGRES_PASSWORD'):
        monkeypatch.setenv(name, '')
        monkeypatch.delenv(name)
    path = tmp_path / '.env'
    path.write_text(
        'ANTHROPIC_API_KEY=synthetic-anthropic-placeholder\nANTHROPIC_MODEL=claude-haiku-5-5\n'
        'DATABASE_URL=postgresql://synthetic.invalid/demo\nOLLAMA_URL=http://localhost:11434\n'
        'MCP_JARVIS_KNOWLEDGE_TOKEN=unrelated-synthetic-placeholder\n'
        'ZOHO_CLIQ_API_TOKEN=unrelated-synthetic-placeholder\nPOSTGRES_PASSWORD=unrelated-placeholder\n', encoding='utf-8',
    )
    load_ai_settings(path)
    assert os.environ['ANTHROPIC_API_KEY'] == 'synthetic-anthropic-placeholder'
    assert os.environ['ANTHROPIC_MODEL'] == 'claude-haiku-5-5'
    assert os.environ['DATABASE_URL'] == 'postgresql://synthetic.invalid/demo'
    assert os.environ['OLLAMA_URL'] == 'http://localhost:11434'
    assert 'MCP_JARVIS_KNOWLEDGE_TOKEN' not in os.environ
    assert 'ZOHO_CLIQ_API_TOKEN' not in os.environ
    assert 'POSTGRES_PASSWORD' not in os.environ


def test_root_settings_preserve_process_values(monkeypatch, tmp_path):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'existing-synthetic-placeholder')
    monkeypatch.setenv('ANTHROPIC_MODEL', 'existing-model')
    path = tmp_path / '.env'
    path.write_text('ANTHROPIC_API_KEY=other-synthetic-placeholder\nANTHROPIC_MODEL=other-model\n', encoding='utf-8')
    load_ai_settings(path)
    assert os.environ['ANTHROPIC_API_KEY'] == 'existing-synthetic-placeholder'
    assert os.environ['ANTHROPIC_MODEL'] == 'existing-model'


def test_explicit_empty_process_value_is_preserved(monkeypatch, tmp_path):
    monkeypatch.setenv('ANTHROPIC_API_KEY', '')
    path = tmp_path / '.env'
    path.write_text('ANTHROPIC_API_KEY=synthetic-placeholder\n', encoding='utf-8')
    load_ai_settings(path)
    assert os.environ['ANTHROPIC_API_KEY'] == ''


def test_root_values_are_not_interpolated(monkeypatch, tmp_path):
    monkeypatch.setenv('DATABASE_URL', '')
    monkeypatch.delenv('DATABASE_URL')
    monkeypatch.setenv('SYNTHETIC_REFERENCE', 'should-not-expand')
    path = tmp_path / '.env'
    path.write_text("DATABASE_URL='literal-${SYNTHETIC_REFERENCE}'\n", encoding='utf-8')
    load_ai_settings(path)
    assert os.environ['DATABASE_URL'] == 'literal-${SYNTHETIC_REFERENCE}'


@pytest.mark.parametrize('name', ['ANTHROPIC_API_KEY', 'ANTHROPIC_MODEL'])
@pytest.mark.parametrize('value', [None, '', '  '])
def test_missing_anthropic_settings_are_rejected(monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    client = Mock()
    monkeypatch.setattr(llm.httpx, 'Client', client)
    with pytest.raises(ValueError, match=f'{name} must be set'):
        llm.generate_answer('Hvor langt er ferievarslet?', [])
    client.assert_not_called()
