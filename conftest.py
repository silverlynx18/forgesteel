"""Test-session path hygiene for Forge Steel.

Why this file exists
--------------------
``pytest backend_sync/tests`` used to die during collection with::

    ImportError: cannot import name 'ArgsKwargs' from 'pydantic_core._pydantic_core'

That is *not* a defect in this repository.  An ambient ``PYTHONPATH`` pointing
at another interpreter's ``site-packages`` (for example a Python 3.14 tooling
venv) is prepended to ``sys.path``, so ``import pydantic`` loads a pure-Python
copy from that tree while its compiled ``pydantic_core`` extension is built for
the wrong CPython ABI and refuses to load.

The guard below drops ``site-packages``/``dist-packages`` entries that belong to
a *different* interpreter than the one running the tests, which is never
correct for a project venv.  Entries that are plain source paths (e.g. the
``pythonpath = backend_sync`` setting in ``pytest.ini``) are left untouched.
"""

from __future__ import annotations

import sys
import sysconfig
from pathlib import Path

_PACKAGE_DIR_NAMES = ("site-packages", "dist-packages")


def _own_scheme_roots() -> tuple[Path, ...]:
    roots = set()
    for key in ("purelib", "platlib"):
        value = sysconfig.get_paths().get(key)
        if value:
            roots.add(Path(value).resolve())
    return tuple(roots)


def _prune_foreign_site_packages() -> list[str]:
    own_roots = _own_scheme_roots()
    removed: list[str] = []

    for entry in list(sys.path):
        if not entry:
            continue
        path = Path(entry)
        if not path.is_absolute():
            continue
        if not any(part in _PACKAGE_DIR_NAMES for part in path.parts):
            continue
        try:
            resolved = path.resolve()
        except OSError:  # pragma: no cover - unresolvable path
            continue
        if any(resolved == root for root in own_roots):
            continue
        if any(root in resolved.parents for root in own_roots):
            continue
        sys.path.remove(entry)
        removed.append(entry)

    return removed


PRUNED_PATHS = _prune_foreign_site_packages()
