from __future__ import annotations

import dataclasses
import pathlib
import queue
import typing
import weakref
import shutil

if typing.TYPE_CHECKING:
    import typing_extensions as ty


@dataclasses.dataclass
class WorkDirPool:
    """
    A WorkDirPool hands out a fixed number of working directories under `base_dir`.
    use `new` or `from_restart` to create a pool.

    Directories are created on first use and reused after release, most
    recently released first. A `WorkDirPool` is safe for use by multiple
    threads.
    """

    base_dir: pathlib.Path = pathlib.Path(".")

    _stack: queue.LifoQueue[pathlib.Path | None] = dataclasses.field(
        default_factory=queue.LifoQueue
    )

    def __post_init__(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def new(
        cls,
        parent: pathlib.Path = pathlib.Path("."),
        size: int = 1,
    ) -> ty.Self:
        """
        `new` returns a pool of `size` directories under `parent`.

        It creates parent if it does not exist. The directories themselves are
        not created until they are acquired.
        """
        self = cls(base_dir=parent)
        for _ in range(size):
            self._stack.put(None)
        return self

    @classmethod
    def from_restart(
        cls,
        parent: pathlib.Path = pathlib.Path("."),
        size: int = 1,
    ) -> ty.Self:
        """
        `from_restart` returns a pool of `size` directories under `parent`, one
        of which _could_ be a restart directory.

        The restart directory is the one reported by
        `find_or_create_restart_workdir`. The remaining directories are not
        created until they are acquired.
        """
        workdir = find_or_create_restart_workdir(parent)
        self = cls(base_dir=parent)
        self._stack.put(workdir)
        for _ in range(size - 1):
            self._stack.put(None)
        return self

    def acquire(
        self,
        timeout: float | None = None,
        clean_on_release: bool = False,
    ) -> WorkDir:
        """
        `acquire` returns a `WorkDir` from the pool, creating its directory if
        needed.

        It blocks until a directory is available. If `timeout` is not None, it
        waits at most timeout seconds and then raises `queue.Empty`.

        If `clean_on_release` is True, the contents of the directory are
        removed when the `WorkDir` is released.
        """
        path = self._stack.get(timeout=timeout)
        if path is None:
            path = create_workdir(self.base_dir)
        return WorkDir(self, path, clean_on_release=clean_on_release)

    def _release(self, path: pathlib.Path, clean: bool = False) -> None:
        if clean:
            for item in path.iterdir():
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        self._stack.put(path)


def find_or_create_restart_workdir(parent: pathlib.Path) -> pathlib.Path:
    """
    `find_or_create_restart_workdir` returns the working directory to restart
    from in parent.

    If parent contains exactly one existing working directory, it is returned.
    Otherwise a new one is created with `create_workdir`. If parent contains
    more than one, the choice is ambiguous and a `UserWarning` is issued before
    the new directory is created.
    """
    import warnings

    workdirs = find_workdir(parent)
    if len(workdirs) > 1:
        warnings.warn(
            "More than one existing workdir, cannot restart", UserWarning, stacklevel=2
        )
    elif len(workdirs) == 1:
        return workdirs[0]
    return create_workdir(parent)


def find_workdir(parent: pathlib.Path) -> list[pathlib.Path]:
    """
    `find_workdir` returns the paths directly under parent whose names match
    "*_ngen_*_worker".

    The paths are returned in no particular order. The list is empty if there
    are no matches.
    """
    return list(parent.glob("*_ngen_*_worker"))


class WorkDir:
    """
    A WorkDir is a directory checked out from a `WorkDirPool`.
    Don't create an instance directly.


    The directory is returned to the pool when release is called, when the
    `WorkDir` exits its context manager, or when the `WorkDir` is garbage
    collected, whichever comes first.
    """

    def __init__(
        self,
        pool: WorkDirPool,
        path: pathlib.Path,
        clean_on_release: bool = False,
    ) -> None:

        self._path = path
        # Runs pool.release(path) once: on release(), or when this object is collected.
        self._finalizer = weakref.finalize(
            self, pool._release, path, clean=clean_on_release
        )

    @property
    def path(self) -> pathlib.Path:
        """
        `path` returns the path of the directory.

        It raises `RuntimeError` if the `WorkDir` has been released.
        """
        if not self._finalizer.alive:
            raise RuntimeError("workdir used after release")
        return self._path

    def release(self) -> None:
        """
        `release` returns the directory to its pool.

        Only the first call has any effect.
        """
        self._finalizer()

    def __enter__(self) -> ty.Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def create_workdir(parent: pathlib.Path | None = None) -> pathlib.Path:
    """
    `create_workdir` creates a new temporary directory whose name ends in
    "_worker" and returns its path. The directory's permissions are subject
    to the current user's umask.

    It is the caller's responsibility to remove the directory when it is no
    longer needed.
    """

    import datetime
    import tempfile

    # a little hacky... create tmpdir really for the name only
    # remove it, then create it with normal permissions
    workdir = pathlib.Path(
        tempfile.mkdtemp(
            dir=parent,
            prefix=f"{datetime.datetime.now().strftime('%Y%m%d%H%M')}_ngen_",
            suffix="_worker",
        )
    ).resolve()
    shutil.rmtree(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    return workdir
