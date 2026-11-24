from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.db.database import make_database
from backend.app.db.models import Entity, Repository
from backend.app.main import create_app
from backend.app.services import scanner

TOKEN = 'scalability-' + 'x' * 32


def test_unchanged_scan_skips_resolution_and_cancel_rolls_back(tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    root.mkdir()
    source = root / 'source.py'
    source.write_text('def helper(): return 1\ndef run(): return helper()\n')
    sessions = make_database(tmp_path / 'db')
    with sessions() as session:
        repo = Repository(id='repo', path=str(root), name='repo')
        session.add(repo)
        session.commit()
        scanner.scan(session, repo, {})
        original = {e.id for e in session.scalars(select(Entity))}
        def fail(*args):
            raise AssertionError('Unchanged scan must not resolve')
        monkeypatch.setattr(scanner, 'resolve', fail)
        progress = {}
        scanner.scan(session, repo, progress)
        assert progress['unchanged'] == 1
        source.write_text('def changed(): return 2\n')
        # Cancel after extraction, before resolving or committing.
        progress = {}
        with pytest.raises(scanner.ScanCancelled):
            scanner.scan(session, repo, progress, lambda: progress.get("parsed", 0) > 0)
        session.rollback()
        assert {e.id for e in session.scalars(select(Entity))} == original


def test_cancel_duplicate_and_shutdown(tmp_path, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def slow_scan(session, repo, progress, cancelled):
        entered.set()
        assert release.wait(5)
        while not cancelled():
            time.sleep(.001)
        raise scanner.ScanCancelled()
    monkeypatch.setattr('backend.app.main.scan', slow_scan)
    app = create_app(tmp_path / 'db', TOKEN)
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        project = client.post('/api/projects/open', json={'path': str(tmp_path)}).json()
        base = '/api/projects/' + project['id']
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(lambda _: client.post(base + '/scan').status_code, range(8)))
        assert codes.count(202) == 1 and codes.count(409) == 7
        assert entered.wait(2)
        assert client.post(base + '/scan').status_code == 409
        assert client.get('/health').status_code == 200
        assert client.post(base + '/cancel').status_code == 202
        release.set()
        for _ in range(100):
            status = client.get(base + '/status').json()
            if status['status'] == 'cancelled':
                break
            time.sleep(.01)
        assert status['status'] == 'cancelled'
        # Leaving the lifespan cancels an active worker and joins it.
        assert client.post(base + '/scan').status_code == 202


def test_flow_preserves_cross_file_targets(tmp_path):
    (tmp_path / 'a.py').write_text('from b import helper\ndef run(): return helper()\n')
    (tmp_path / 'b.py').write_text('def helper(): return 1\n')
    app = create_app(tmp_path / 'db', TOKEN)
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        project = client.post('/api/projects/open', json={'path': str(tmp_path)}).json()
        base = '/api/projects/' + project['id']
        client.post(base + '/scan')
        for _ in range(200):
            if client.get(base + '/status').json()['status'] != 'running':
                break
            time.sleep(.01)
        symbols = client.get(base + '/symbols').json()
        run = next(e for e in symbols if e['name'] == 'run')
        helper = next(e for e in symbols if e['name'] == 'helper')
        graph = client.get(base + '/functions/' + run['id'] + '/flow?include_calls=true').json()
        assert any(call['target_id'] == helper['id']
                   for node in graph['nodes'] for call in node['metadata'].get('calls', []))


def test_existing_database_gets_foreign_key_index(tmp_path):
    sessions = make_database(tmp_path / 'db')
    engine = sessions.kw['bind']
    with engine.begin() as connection:
        connection.exec_driver_sql('DROP INDEX ix_entities_target_file_id')
    engine.dispose()
    sessions = make_database(tmp_path / 'db')
    with sessions.kw['bind'].connect() as connection:
        names = {row[1] for row in connection.exec_driver_sql('PRAGMA index_list(entities)')}
        assert 'ix_entities_target_file_id' in names
    sessions.kw['bind'].dispose()


def test_worker_failure_allows_retry(tmp_path, monkeypatch):
    import backend.app.main as main
    real_scan = main.scan
    def failed(*args):
        raise RuntimeError('injected failure')
    monkeypatch.setattr(main, 'scan', failed)
    app = create_app(tmp_path / 'db', TOKEN)
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        project = client.post('/api/projects/open', json={'path': str(tmp_path)}).json()
        base = '/api/projects/' + project['id']
        client.post(base + '/scan')
        for _ in range(200):
            status = client.get(base + '/status').json()
            if status['status'] != 'running':
                break
            time.sleep(.01)
        assert status['status'] == 'error'
        monkeypatch.setattr(main, 'scan', real_scan)
        assert client.post(base + '/scan').status_code == 202
        for _ in range(200):
            status = client.get(base + '/status').json()
            if status['status'] != 'running':
                break
            time.sleep(.01)
        assert status['status'] == 'complete'


def test_dependency_overview_matches_full_graph(tmp_path):
    from backend.app.services.graph_builder import build_graph
    from backend.app.db.models import SourceFile
    root = tmp_path / 'repo'
    root.mkdir()
    for i in range(12):
        (root / f'm{i:02}.py').write_text(f'import m{(i + 1) % 12:02}\n')
    path = tmp_path / 'db'
    sessions = make_database(path)
    with sessions() as session:
        repo = Repository(id='repo', path=str(root), name='repo')
        session.add(repo)
        session.commit()
        scanner.scan(session, repo, {})
        files = list(session.scalars(select(SourceFile).order_by(SourceFile.path)))
        entities = list(session.scalars(select(Entity).order_by(Entity.file_id, Entity.start_byte)))
        expected = {limit: build_graph(files, entities, limit=limit) for limit in (1, 5, 20)}
        focused = build_graph(files, entities, start=files[4].id, limit=5)
    app = create_app(path, TOKEN)
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        for limit, result in expected.items():
            assert client.get(f'/api/projects/repo/graph?limit={limit}').json() == result
        assert client.get(f'/api/projects/repo/graph?start={files[4].id}&limit=5').json() == focused
    sessions.kw['bind'].dispose()


def test_graph_backpressure_keeps_health_responsive(tmp_path, monkeypatch):
    import backend.app.main as main
    entered, release = threading.Event(), threading.Event()
    real_build = main.build_graph
    def slow_graph(*args):
        entered.set()
        assert release.wait(5)
        return real_build(*args)
    monkeypatch.setattr(main, 'build_graph', slow_graph)
    app = create_app(tmp_path / 'db', TOKEN)
    with TestClient(app) as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        project = client.post('/api/projects/open', json={'path': str(tmp_path)}).json()
        url = '/api/projects/' + project['id'] + '/graph'
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(client.get, url)
            assert entered.wait(2)
            try:
                assert client.get(url).status_code == 429
                assert client.get('/health').status_code == 200
            finally:
                release.set()
            assert pending.result().status_code == 200
        assert client.get(url).status_code == 200
