from hashlib import sha256
from pathlib import Path
from time import perf_counter

from pathspec import GitIgnoreSpec
from sqlalchemy import delete, func, insert, select

from ..db.models import Entity, SourceFile
from .extractor import ANALYSIS_VERSION, extract, stable
from .flow_structure import FLOW_VERSION
from .parser import EXTENSIONS, parse
from .resolver import resolve

IGNORED = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "coverage",
    ".next",
    ".pytest_cache",
}
MAX_FILE_BYTES = 2 * 1024 * 1024


def discover(root):
    """Do not follow symlinks. Apply nested gitignore files with local paths."""

    def visit(folder, rules):
        ignore = folder / ".gitignore"
        if ignore.is_file() and not ignore.is_symlink():
            try:
                rules = [
                    *rules,
                    (folder, GitIgnoreSpec.from_lines(ignore.read_text().splitlines())),
                ]
            except (OSError, UnicodeError):
                pass
        for item in sorted(folder.iterdir()):
            if item.is_symlink():
                continue
            directory = item.is_dir()
            if directory and item.name in IGNORED:
                continue
            ignored = False
            for base, spec in rules:
                match = spec.check_file(
                    item.relative_to(base).as_posix() + ("/" if directory else "")
                )
                if match.include is not None:
                    ignored = match.include
            if ignored:
                continue
            if directory:
                yield from visit(item, rules)
            elif item.is_file():
                yield item

    yield from visit(root, [])


class ScanCancelled(Exception):
    """Cooperative cancellation; callers must roll back the transaction."""


def scan(session, repository, progress, cancelled=lambda: False):
    def checkpoint():
        if cancelled():
            raise ScanCancelled()

    checkpoint()
    root = Path(repository.path)
    existing = {
        f.path: f
        for f in session.scalars(
            select(SourceFile).where(SourceFile.repository_id == repository.id)
        )
    }
    outdated = set(
        session.scalars(
            select(Entity.file_id)
            .where(
                Entity.repository_id == repository.id,
                (
                    Entity.kind.in_(["function", "method"])
                    & Entity.details["flow_version"]
                    .as_integer()
                    .is_distinct_from(FLOW_VERSION)
                )
                | Entity.details["analysis_version"]
                .as_integer()
                .is_distinct_from(ANALYSIS_VERSION),
            )
            .distinct()
        )
    )
    paths = []
    progress.update(phase="discovering", discovered=0)
    for path in discover(root):
        checkpoint()
        paths.append(path)
        progress["discovered"] = len(paths)
    progress.update(
        discovered=len(paths), parsed=0, skipped=0, errors=0, unchanged=0, deleted=0,
        parse_seconds=0.0, resolve_seconds=0.0, commit_seconds=0.0,
    )
    progress["phase"] = "parsing"
    changed = False
    seen = set()
    for path in paths:
        checkpoint()
        relative = path.relative_to(root).as_posix()
        seen.add(relative)
        language = EXTENSIONS.get(path.suffix.lower(), "unsupported")
        file = existing.get(relative)
        errors = []
        try:
            stat = path.stat()
            if stat.st_size > MAX_FILE_BYTES:
                raise ValueError("File exceeds the 2 MiB analysis limit")
            source = path.read_bytes()
            digest = sha256(source).hexdigest()
            if (
                file
                and file.id not in outdated
                and file.content_hash == digest
                and file.language == language
            ):
                progress["unchanged"] += 1
                progress["skipped"] += 1
                file.modified = stat.st_mtime
                continue
            if language != "unsupported":
                source.decode("utf-8")
                if b"\0" in source:
                    raise ValueError("Binary source file")
            status = "unsupported" if language == "unsupported" else "parsed"
        except (OSError, UnicodeError, ValueError) as exc:
            source = b""
            digest = ""
            stat = None
            status = "error"
            errors = [{"message": str(exc)}]
        changed = True
        if file:
            session.execute(delete(Entity).where(Entity.file_id == file.id))
        else:
            file = SourceFile(
                id=stable(repository.id, relative),
                repository_id=repository.id,
                path=relative,
            )
            session.add(file)
        file.language = language
        file.content_hash = digest
        file.size = stat.st_size if stat else 0
        file.modified = stat.st_mtime if stat else 0
        file.status = status
        file.errors = errors
        session.flush()
        if status == "parsed":
            try:
                started = perf_counter()
                rows, errors = extract(
                    repository.id, file.id, source, parse(source, language), language
                )
                progress["parse_seconds"] += perf_counter() - started
                # Insert scope parents before children; targets are populated in the resolution pass.
                if rows:
                    session.execute(insert(Entity).execution_options(render_nulls=True), rows)
                    session.flush()
                file.errors = errors
                file.status = "syntax_error" if errors else "parsed"
                progress["parsed"] += 1
            except (ValueError, RecursionError) as exc:
                file.status = "error"
                file.errors = [{"message": str(exc)}]
        else:
            progress["skipped"] += 1
        progress["errors"] += len(file.errors)
    for relative, file in existing.items():
        if relative not in seen:
            changed = True
            session.delete(file)
            progress["deleted"] += 1
    session.flush()
    checkpoint()
    if not changed:
        symbols = session.scalar(
            select(func.count()).select_from(Entity).where(
                Entity.repository_id == repository.id,
                Entity.kind.in_(["function", "class", "method", "variable", "parameter"]),
            )
        )
        errors = sum(len(f.errors) for f in existing.values())
        session.commit()
        progress.update(status="complete", phase="complete", symbols=symbols, errors=errors)
        return
    progress["phase"] = "resolving"
    files = list(
        session.scalars(
            select(SourceFile).where(SourceFile.repository_id == repository.id)
        )
    )
    entities = list(
        session.scalars(select(Entity).where(Entity.repository_id == repository.id))
    )
    started = perf_counter()
    resolve(files, entities, checkpoint)
    progress["resolve_seconds"] = perf_counter() - started
    checkpoint()
    progress["phase"] = "committing"
    started = perf_counter()
    session.commit()
    progress["commit_seconds"] = perf_counter() - started
    progress.update(
        status="complete", phase="complete",
        errors=sum(len(f.errors) for f in files),
        symbols=sum(
            e.kind in {"function", "class", "method", "variable", "parameter"}
            for e in entities
        ),
    )
