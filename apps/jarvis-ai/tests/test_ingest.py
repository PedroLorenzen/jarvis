from unittest.mock import MagicMock, Mock

import pytest

import ingest


def test_ingestion_reads_markdown_and_saves_sources(monkeypatch, tmp_path):
    (tmp_path / 'demo.md').write_text('Opdigtet procedure', encoding='utf-8')
    (tmp_path / 'ignored.txt').write_text('Ignore', encoding='utf-8')
    connection = MagicMock()
    connection.__enter__.return_value.execute.return_value.fetchone.return_value = (None,)
    connection.__enter__.return_value.execute.return_value.fetchall.return_value = []
    monkeypatch.setattr(ingest, 'connect_database', lambda: connection)
    monkeypatch.setattr(ingest, 'embed_text', Mock(return_value=[0.25]))
    save = Mock()
    monkeypatch.setattr(ingest, 'save_document', save)
    assert ingest.ingest_documents(tmp_path) == 1
    save.assert_called_once_with(connection.__enter__.return_value, 'demo.md', 'Opdigtet procedure', [0.25])


def test_missing_documents_are_rejected(tmp_path):
    with pytest.raises(ValueError, match='No Markdown'):
        ingest.ingest_documents(tmp_path)
