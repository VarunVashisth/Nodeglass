from hashlib import sha256
from pathlib import Path

from ..db.models import Entity, Repository, SourceFile
from .scanner import MAX_FILE_BYTES


def source_preview(repo: Repository, source_file: SourceFile, entity: Entity) -> tuple[str, int, str | None]:
    snippet, warning = "", None
    try:
        root = Path(repo.path)
        path = (root / source_file.path).resolve(strict=True)
        if not path.is_relative_to(root) or path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("Source path is unsafe or oversized")
        source = path.read_bytes()
        if sha256(source).hexdigest() != source_file.content_hash:
            raise ValueError("Source has changed; rescan for an accurate preview")
        lines = source.decode("utf-8").splitlines()
        snippet = "\n".join(lines[max(0, entity.line - 2):min(len(lines), entity.end_line + 1, entity.line + 60)])
    except (OSError, UnicodeError, ValueError) as exc:
        warning = str(exc)
    return snippet, max(1, entity.line - 1), warning

