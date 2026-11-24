"""Run native-parser regression coverage in a child so a segfault fails one test."""
import subprocess
import sys
from pathlib import Path


def test_large_source_positions_do_not_corrupt_parser_memory():
    script = '''
import gc
from backend.app.services.parser import parse
from backend.app.services.extractor import extract
source = ''.join(
    f'def f{i}():\\n    value = "' + 'x' * 300 + '"\\n    return value\\n\\n'
    for i in range(120)
).encode()
for _ in range(5):
    tree = parse(source, 'python')
    rows, errors = extract('repo', 'file', source, tree, 'python')
    assert not errors
    functions = [r for r in rows if r['kind'] == 'function']
    assert len(functions) == 120
    assert functions[-1]['line'] == 477
    assert functions[-1]['end_line'] == 479
    assert any(r['end_column'] > 256 for r in rows)
    gc.collect()
print('ok')
'''
    result = subprocess.run(
        [sys.executable, '-X', 'faulthandler', '-c', script],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ok'
