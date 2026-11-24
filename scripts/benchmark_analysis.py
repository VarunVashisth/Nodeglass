"""Synthetic end-to-end benchmark: python -m scripts.benchmark_analysis --files 1000."""
import argparse
import json
import os
import sqlite3
import resource
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event

from backend.app.main import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--files', type=int, default=1000)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='nodeglass-bench-') as directory:
        root = Path(directory) / 'repo'
        root.mkdir()
        for i in range(args.files):
            folder = root / f'pkg{i // 100}'
            folder.mkdir(exist_ok=True)
            (folder / f'm{i}.py').write_text(
                f'from .m{(i // 100) * 100} import helper\n'
                'def helper(value):\n    return value + 1\n'
                'def run(value):\n    callback = helper\n    return callback(value)\n'
            )
        source_bytes = sum(path.stat().st_size for path in root.rglob("*.py"))
        app = create_app(Path(directory) / 'analysis.db', 'benchmark-' + 'x' * 32)
        sql = {'sql_seconds': 0., 'statements': 0}
        @event.listens_for(app.state.sessions.kw['bind'], 'before_cursor_execute')
        def before(conn, *unused):
            conn.info['bench_start'] = time.perf_counter()
        @event.listens_for(app.state.sessions.kw['bind'], 'after_cursor_execute')
        def after(conn, *unused):
            sql['sql_seconds'] += time.perf_counter() - conn.info['bench_start']
            sql['statements'] += 1
        with TestClient(app) as client:
            client.headers['Authorization'] = 'Bearer benchmark-' + 'x' * 32
            project = client.post('/api/projects/open', json={'path': str(root)}).json()
            base = '/api/projects/' + project['id']
            results = []
            for mode in ('cold', 'unchanged', 'one_changed'):
                if mode == 'one_changed':
                    with (root / 'pkg0/m0.py').open('a') as stream:
                        stream.write('\n# changed\n')
                sql.update(sql_seconds=0., statements=0)
                wall, cpu = time.perf_counter(), time.process_time()
                assert client.post(base + '/scan').status_code == 202
                latencies = []
                while True:
                    tick = time.perf_counter()
                    assert client.get('/health').status_code == 200
                    status = client.get(base + '/status').json()
                    latencies.append(time.perf_counter() - tick)
                    if status['status'] != 'running':
                        break
                    time.sleep(.05)
                elapsed = time.perf_counter() - wall
                assert status['status'] == 'complete', status
                cpu_seconds = time.process_time() - cpu
                scan_sql = dict(sql)
                graph_start = time.perf_counter()
                graph = client.get(base + '/graph').json()
                graph_seconds = time.perf_counter() - graph_start
                results.append(dict(mode=mode, seconds=elapsed, cpu_seconds=cpu_seconds,
                    parsed=status['parsed'], files_per_second=args.files/elapsed,
                    peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                    health_status_p95_ms=sorted(latencies)[int((len(latencies)-1)*.95)]*1000,
                    health_status_max_ms=max(latencies)*1000,
                    dependency_graph_seconds=graph_seconds, graph_nodes=len(graph['nodes']),
                    parse_seconds=status.get('parse_seconds'), resolve_seconds=status.get('resolve_seconds'),
                    commit_seconds=status.get('commit_seconds'),
                    parsing_files_per_second=(status['parsed']/status['parse_seconds']
                        if status.get('parse_seconds') else None),
                    database_mib=(Path(directory)/'analysis.db').stat().st_size/1024**2,
                    wal_mib=(Path(directory)/'analysis.db-wal').stat().st_size/1024**2, **scan_sql))
                print(f'{args.files} files {mode}: {elapsed:.3f}s', file=sys.stderr, flush=True)
            with app.state.sessions.kw['bind'].connect() as connection:
                entity_count = connection.exec_driver_sql('SELECT count(*) FROM entities').scalar_one()
            print(json.dumps({'files': args.files, 'source_bytes': source_bytes,
                'entities': entity_count, 'python': sys.version.split()[0],
                'sqlite': sqlite3.sqlite_version, 'logical_cpus': os.cpu_count(),
                'results': results}, indent=2))

if __name__ == '__main__':
    main()
