"""Private working directory under a caller-selected writable parent."""
from contextlib import contextmanager
from pathlib import Path
from shutil import rmtree
from uuid import uuid4


@contextmanager
def working_directory(parent, prefix):
    parent = Path(parent).resolve(strict=True)
    path = parent / (prefix + uuid4().hex)
    path.mkdir()
    try:
        yield path
    finally:
        if path.exists() and path.resolve().parent == parent and not path.is_symlink():
            rmtree(path)
