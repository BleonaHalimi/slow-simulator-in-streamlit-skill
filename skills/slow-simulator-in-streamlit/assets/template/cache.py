"""Results on disk that are never stale and never half-written. Also useful on its own, without the worker.

from cache import Cache
cache = Cache("results", code="physics.py")
path = cache.path({"x": 2.0})           # None of the names need choosing by hand
save(path, signal=array)                # numpy arrays
"""

import ast
import hashlib
import io
import json
import os
import threading
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

import numpy as np


def local_sources(file: Path) -> list[Path]:
    """`file` and every module beside it or below that it imports, directly or through others. Editing any of them must give new
    results; a list kept by hand is forgotten sooner or later. Data files and files elsewhere are not found: add them."""
    found, waiting = [], [Path(file).resolve()]
    root = waiting[0].parent
    while waiting:
        file = waiting.pop()
        if file in found:
            continue
        found.append(file)
        for node in ast.walk(ast.parse(file.read_bytes())):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else []
                names += [f"{node.module}.{a.name}" if node.module else a.name for a in node.names]
            for name in names:
                for folder in {file.parent, file.parent.parent, root}:  # `from . import`, `from .. import`, `import`
                    parts = folder.joinpath(*name.split("."))
                    waiting += [p for p in (parts.with_suffix(".py"), parts / "__init__.py") if p.is_file()]
    return sorted(found)


class Cache:
    def __init__(self, folder, code, extra: Sequence[Path] = (), packages: Sequence[str] = ()) -> None:
        """`extra`: data files, and `packages`: installed packages, that can change a result."""
        self.folder, self._code = Path(folder).resolve(), Path(code).resolve()
        self._extra = [Path(p).resolve() for p in extra]
        self._packages = [f"{p} {version(p)}" for p in packages]

    def code_now(self) -> list[str]:
        files = [*local_sources(self._code), *self._extra]
        return [hashlib.sha256(f.read_bytes()).hexdigest() for f in files] + self._packages

    def path(self, job: dict, code: list[str] | None = None, suffix: str = ".npz") -> Path:
        """Where this job's result belongs. Take it once per job: if the code is edited while the job runs, a second
        call gives another name."""
        key = json.dumps([job, code or self.code_now()], sort_keys=True)  # the order of a dict does not matter
        return self.folder / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}{suffix}"


def write(path: Path, content: bytes) -> None:
    """Write under a name of its own, then rename, so that readers and other processes see all of the file or none.

    A result that exists is left alone: its name says what it holds, and on Windows, replacing a file fails while
    another process has it open."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.part")
    partial.write_bytes(content)
    try:
        os.rename(partial, path)
    except OSError:  # on Windows, another process finished the same result first
        partial.unlink()
        if not path.exists():
            raise


def save(path: Path, **arrays: np.ndarray) -> None:
    buffer = io.BytesIO()
    np.savez_compressed(buffer, **arrays)
    write(path, buffer.getvalue())
