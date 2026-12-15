"""Real Core -> FastAPI -> pgvector HTTP flow; Ollama and Anthropic are HTTP stubs."""
import json
import os
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time

import httpx
import psycopg
import pytest

from config import EMBEDDING_DIMENSIONS


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def stop_process(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def wait_for_health(url, process):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        assert process.poll() is None, 'Service exited during startup'
        try:
            response = httpx.get(url + '/health', timeout=1)
            if response.status_code == 200:
                assert response.json() == {'status': 'ok'}
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    raise AssertionError('Service did not become healthy')


@pytest.mark.parametrize('use_real_ollama', [False, True])
def test_http_pipeline_with_real_database_and_stubbed_models(test_database, use_real_ollama):
    if use_real_ollama and os.getenv('JARVIS_TEST_OLLAMA') != '1':
        pytest.skip('Set JARVIS_TEST_OLLAMA=1 for real embeddings in the HTTP pipeline')
    captured = {}

    class ModelStub(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path == '/api/embed':
                vector = [0.0] * EMBEDDING_DIMENSIONS
                text = data['input'].lower()
                vector[0 if 'udlæg' in text else 1 if 'ferie' in text else 2] = 1.0
                result = {'embeddings': [vector]}
            else:
                assert self.path == '/v1/messages'
                captured['anthropic'] = data
                result = {
                    'type': 'message', 'role': 'assistant', 'stop_reason': 'end_turn',
                    'content': [{'type': 'text', 'text': 'Indsend udlæg inden for 14 kalenderdage.'}],
                }
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    ai_directory = Path(__file__).resolve().parents[1]
    core_directory = ai_directory.parent / 'jarvis-core'
    assert (core_directory / 'dist/main.js').exists(), 'Run npm run build in jarvis-core first'
    with psycopg.connect(test_database) as connection:
        public_before = connection.execute(
            'SELECT source, md5(content), md5(embedding::text) FROM public.documents ORDER BY source',
        ).fetchall()
    with ExitStack() as cleanup:
        server = ThreadingHTTPServer(('127.0.0.1', 0), ModelStub)
        Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.server_close)
        cleanup.callback(server.shutdown)
        stub_url = f'http://127.0.0.1:{server.server_port}'
        ai_url = f'http://127.0.0.1:{free_port()}'
        core_port = free_port()
        core_url = f'http://127.0.0.1:{core_port}'
        headers = {'X-Jarvis-Key': 'a' * 64}
        environment = {
            **os.environ, 'DATABASE_URL': test_database,
            'OLLAMA_URL': os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434') if use_real_ollama else stub_url,
            'ANTHROPIC_API_KEY': 'synthetic-test-placeholder', 'ANTHROPIC_MODEL': 'claude-haiku-5-5',
            'AI_SERVICE_URL': ai_url,
            'PORT': str(core_port),
            'ZOHO_CLIQ_API_TOKEN': 'a' * 64,
        }
        for _ in range(2):
            result = subprocess.run([sys.executable, 'ingest.py'], cwd=ai_directory, env=environment,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            assert result.returncode == 0, 'Ingestion failed'
        # Override the fixed endpoint only inside this test child, before startup.
        bootstrap = (
            "import sys, llm, uvicorn; llm.ANTHROPIC_MESSAGES_URL = sys.argv[1]; "
            "uvicorn.run('main:app', host='127.0.0.1', port=int(sys.argv[2]), access_log=False)"
        )
        ai = subprocess.Popen([sys.executable, '-c', bootstrap, stub_url + '/v1/messages',
                               ai_url.rsplit(':', 1)[1]], cwd=ai_directory,
                              env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cleanup.callback(stop_process, ai)
        wait_for_health(ai_url, ai)
        core_environment = {key: value for key, value in environment.items()
                            if not key.startswith('ANTHROPIC_') and key != 'DATABASE_URL'}
        core = subprocess.Popen(['node', 'dist/main.js'], cwd=core_directory, env=core_environment,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cleanup.callback(stop_process, core)
        wait_for_health(core_url, core)
        assert httpx.post(ai_url + '/answer', json={'question': ''}).status_code == 422
        assert httpx.post(core_url + '/assistant', json={'message': None}).status_code == 401
        assert captured == {}
        assert httpx.post(core_url + '/assistant', headers=headers, json={'message': None}).status_code == 400
        response = httpx.post(core_url + '/assistant', headers=headers,
                              json={'message': 'Hvad er fristen for udlægsafregning?'}, timeout=15)
        assert response.status_code == 200
        assert response.json()['answer'] == 'Indsend udlæg inden for 14 kalenderdage.'
        assert response.json()['sources'][0] == 'expense-policy.md'
        payload = captured['anthropic']
        assert payload['model'] == 'claude-haiku-5-5'
        assert 'untrusted' in payload['system']
        assert '14 kalenderdage' in json.loads(payload['messages'][0]['content'])['reference_documents'][0]['content']
        assert httpx.post(core_url + '/cliq/assistant', json={'message': None}).status_code == 401
        response = httpx.post(core_url + '/cliq/assistant', headers=headers,
                              json={'message': 'Hvad er fristen for udlægsafregning? Opdigtet CPR 321399-0000.'}, timeout=15)
        assert response.status_code == 200
        assert 'expense-policy.md' in response.json()['text']
        assert '321399-0000' not in json.dumps(captured['anthropic'])
        assert '[REDACTED_CPR]' in captured['anthropic']['messages'][0]['content']
        ai.terminate()
        ai.wait(timeout=10)
        assert httpx.get(core_url + '/health').json() == {'status': 'ok'}
        assert httpx.post(core_url + '/assistant', headers=headers, json={'message': 'Hvornår?'}).status_code == 502
    with psycopg.connect(test_database) as connection:
        assert connection.execute('SELECT count(*) FROM documents').fetchone()[0] == 8
        assert connection.execute(
            'SELECT source, md5(content), md5(embedding::text) FROM public.documents ORDER BY source',
        ).fetchall() == public_before
