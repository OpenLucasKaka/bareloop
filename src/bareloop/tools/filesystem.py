import glob
import os
from fnmatch import fnmatchcase
from pathlib import Path

from bareloop.settings import WORKDIR

DEFAULT_IGNORE_PATTERNS = ("node_modules/", "__pycache__/", ".git/")


def _root_path(cwd: str | Path | None) -> Path:
    return Path(cwd).resolve() if cwd is not None else WORKDIR.resolve()


def _resolve_path(path: str, cwd: str | Path | None = None) -> Path:
    root = _root_path(cwd)
    requested = Path(path)
    resolved = (requested if requested.is_absolute() else root / requested).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"path escapes working directory: {path}")
    return resolved


def _ignore_patterns(root: Path) -> tuple[str, ...]:
    try:
        content = _resolve_path(".bareloopignore", root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return DEFAULT_IGNORE_PATTERNS
    except UnicodeDecodeError as error:
        raise ValueError(".bareloopignore is not a UTF-8 text file") from error
    return DEFAULT_IGNORE_PATTERNS + tuple(
        line for raw in content.splitlines() if (line := raw.strip()) and not line.startswith("#")
    )


def _is_ignored(path: Path, root: Path, patterns: tuple[str, ...]) -> bool:
    if not path.is_relative_to(root):
        return False
    relative = path.relative_to(root)
    is_directory = path.is_dir()
    for candidate in (relative, *relative.parents):
        if candidate == Path("."):
            continue
        for pattern in patterns:
            if pattern.endswith("/") and candidate == relative and not is_directory:
                continue
            rooted = pattern.startswith("/") or "/" in pattern.rstrip("/")
            name = candidate.as_posix() if rooted else candidate.name
            if fnmatchcase(name, pattern.strip("/")):
                return True
    return False


def run_edit(
    path: str,
    old_text: str,
    new_text: str,
    cwd: str | Path | None = None,
) -> str:
    try:
        file_path = _resolve_path(path, cwd)
        raw = file_path.read_text(encoding="utf-8")
        if old_text not in raw:
            return f"Error: text not found in {path}"
        file_path.write_text(raw.replace(old_text, new_text, 1), encoding="utf-8")
        return f"Edited {path}"
    except UnicodeDecodeError:
        return f"Error: {path} is not a UTF-8 text file"
    except (OSError, ValueError) as error:
        return f"Error: {error}"


def run_read(
    path: str,
    limit: int | None = None,
    cwd: str | Path | None = None,
) -> str:
    try:
        root = _root_path(cwd)
        file_path = _resolve_path(path, root)
        patterns = _ignore_patterns(root)
        requested = Path(os.path.abspath(root / path))
        if _is_ignored(requested, root, patterns) or _is_ignored(file_path, root, patterns):
            return f"Error: path is ignored by .bareloopignore or default rules: {path}"
        lines = file_path.read_text(encoding="utf-8").splitlines()
        if limit is not None and limit < 1:
            return "Error: limit must be greater than zero"
        if limit is not None and len(lines) > limit:
            remaining = len(lines) - limit
            return "\n".join(lines[:limit]) + f"\n... ({remaining} more lines)"
        return "\n".join(lines)
    except UnicodeDecodeError:
        return f"Error: {path} is not a UTF-8 text file"
    except (OSError, ValueError) as error:
        return f"Error: {error}"


def run_write(path: str, content: str, cwd: str | Path | None = None) -> str:
    try:
        file_path = _resolve_path(path, cwd)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
        return f"Wrote {path}"
    except (OSError, ValueError) as error:
        return f"Error: {error}"


def run_glob(pattern: str, cwd: str | Path | None = None) -> str:
    root = _root_path(cwd)
    try:
        patterns = _ignore_patterns(root)
        matches = []
        for match in glob.iglob(pattern, root_dir=root, recursive=True):
            resolved = (root / match).resolve()
            if not resolved.is_relative_to(root):
                continue
            requested = Path(os.path.abspath(root / match))
            if _is_ignored(requested, root, patterns) or _is_ignored(resolved, root, patterns):
                continue
            matches.append(match)
        return "\n".join(sorted(matches)) if matches else "(no matches)"
    except (OSError, ValueError) as error:
        return f"Error: {error}"
