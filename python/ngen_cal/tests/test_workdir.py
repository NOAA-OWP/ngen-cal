from __future__ import annotations

import gc
import pathlib
import queue
import threading
import types

import pytest

import ngen.cal._workdir as mod
from ngen.cal._workdir import WorkDirPool

# Short timeout so an exhausted pool raises queue.Empty instead of hanging.
NO_WAIT = 0.01


@pytest.fixture(autouse=True)
def created(monkeypatch: pytest.MonkeyPatch) -> list[pathlib.Path]:
    """Replace create_workdir with a fake that makes numbered dirs.

    Returns the list of directories created so far, in order.
    """
    made: list[pathlib.Path] = []

    def fake_create_workdir(base_dir: pathlib.Path) -> pathlib.Path:
        path = base_dir / f"work-{len(made)}"
        path.mkdir()
        made.append(path)
        return path

    monkeypatch.setattr(mod, "create_workdir", fake_create_workdir)
    return made


@pytest.fixture
def restart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> types.SimpleNamespace:
    """Replace find_or_create_restart_workdir with a fake.

    Exposes .path (the restart dir) and .calls (the parents it was called with).
    """
    path = tmp_path / "restart"
    calls: list[pathlib.Path] = []

    def fake_find_or_create(parent: pathlib.Path) -> pathlib.Path:
        calls.append(parent)
        path.mkdir(exist_ok=True)
        return path

    monkeypatch.setattr(mod, "find_or_create_restart_workdir", fake_find_or_create)
    return types.SimpleNamespace(path=path, calls=calls)


def populate(path: pathlib.Path) -> None:
    (path / "file.txt").write_text("x")
    (path / "sub" / "nested").mkdir(parents=True)
    (path / "sub" / "nested" / "deep.txt").write_text("y")


def test_init_creates_missing_base_dir(tmp_path: pathlib.Path) -> None:
    base = tmp_path / "a" / "b" / "c"
    WorkDirPool(base_dir=base)
    assert base.is_dir()


def test_init_accepts_existing_base_dir(tmp_path: pathlib.Path) -> None:
    (tmp_path / "keep.txt").write_text("keep")
    WorkDirPool(base_dir=tmp_path)
    assert (tmp_path / "keep.txt").read_text() == "keep"


def test_new_sets_base_dir(tmp_path: pathlib.Path) -> None:
    base = tmp_path / "pool"
    pool = WorkDirPool.new(base)
    assert pool.base_dir == base
    assert base.is_dir()


def test_new_creates_workdirs_lazily(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    WorkDirPool.new(tmp_path, size=3)
    assert created == []


def test_pools_do_not_share_state(tmp_path: pathlib.Path) -> None:
    pool_a = WorkDirPool.new(tmp_path / "a", size=1)
    pool_b = WorkDirPool.new(tmp_path / "b", size=1)
    _held = pool_a.acquire()
    with pytest.raises(queue.Empty):
        pool_a.acquire(timeout=NO_WAIT)
    assert pool_b.acquire(timeout=NO_WAIT).path.parent == tmp_path / "b"


def test_acquire_creates_workdir_in_base_dir(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    pool = WorkDirPool.new(tmp_path)
    wd = pool.acquire()
    assert wd.path.is_dir()
    assert wd.path.parent == tmp_path
    assert created == [wd.path]


def test_concurrent_acquires_get_distinct_paths(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=3)
    held = [pool.acquire(timeout=NO_WAIT) for _ in range(3)]
    assert len({wd.path for wd in held}) == 3


def test_acquire_times_out_when_exhausted(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=2)
    _held = [pool.acquire(), pool.acquire()]
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


def test_empty_pool_never_hands_out_a_workdir(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=0)
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


def test_released_path_is_reused(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    first = pool.acquire()
    path = first.path
    first.release()

    second = pool.acquire(timeout=NO_WAIT)
    assert second.path == path
    assert len(created) == 1


def test_most_recently_released_path_is_reused_first(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=2)
    a = pool.acquire()
    b = pool.acquire()
    path_a, path_b = a.path, b.path

    a.release()
    b.release()

    next_one = pool.acquire(timeout=NO_WAIT)
    after_that = pool.acquire(timeout=NO_WAIT)
    assert next_one.path == path_b
    assert after_that.path == path_a


def test_blocked_acquire_wakes_on_release(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    first = pool.acquire()
    path = first.path
    got: list[pathlib.Path] = []

    def worker() -> None:
        with pool.acquire(timeout=5) as wd:
            got.append(wd.path)

    thread = threading.Thread(target=worker)
    thread.start()
    first.release()
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert got == [path]


def test_path_raises_after_release(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path)
    wd = pool.acquire()
    wd.release()
    with pytest.raises(RuntimeError, match="after release"):
        _ = wd.path


def test_release_is_idempotent(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire()
    wd.release()
    wd.release()

    # The path went back exactly once: one acquire succeeds, the next does not.
    _held = pool.acquire(timeout=NO_WAIT)
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


def test_context_manager_returns_self_and_releases(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    acquired = pool.acquire()
    with acquired as wd:
        assert wd is acquired
        path = wd.path
        assert path.is_dir()

    with pytest.raises(RuntimeError):
        _ = acquired.path
    assert pool.acquire(timeout=NO_WAIT).path == path


def test_context_manager_releases_and_propagates_on_error(
    tmp_path: pathlib.Path,
) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    with pytest.raises(ValueError, match="boom"):
        with pool.acquire() as wd:
            raise ValueError("boom")

    with pytest.raises(RuntimeError):
        _ = wd.path
    pool.acquire(timeout=NO_WAIT)


def test_release_after_context_exit_is_harmless(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    with pool.acquire() as wd:
        pass
    wd.release()

    _held = pool.acquire(timeout=NO_WAIT)
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


def test_garbage_collection_releases(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire()
    path = wd.path

    del wd
    gc.collect()

    assert pool.acquire(timeout=NO_WAIT).path == path


def test_contents_survive_release_by_default(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire()
    path = wd.path
    populate(path)
    wd.release()

    assert (path / "file.txt").read_text() == "x"
    assert (path / "sub" / "nested" / "deep.txt").read_text() == "y"


def test_clean_on_release_empties_but_keeps_the_dir(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire(clean_on_release=True)
    path = wd.path
    populate(path)
    wd.release()

    assert path.is_dir()
    assert list(path.iterdir()) == []
    assert pool.acquire(timeout=NO_WAIT).path == path


def test_clean_on_release_of_empty_dir(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire(clean_on_release=True)
    path = wd.path
    wd.release()
    assert path.is_dir()


def test_clean_applies_via_context_manager(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    with pool.acquire(clean_on_release=True) as wd:
        path = wd.path
        populate(path)
    assert list(path.iterdir()) == []


def test_clean_applies_on_garbage_collection(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)
    wd = pool.acquire(clean_on_release=True)
    path = wd.path
    populate(path)

    del wd
    gc.collect()

    assert list(path.iterdir()) == []


def test_clean_is_decided_per_acquire(tmp_path: pathlib.Path) -> None:
    pool = WorkDirPool.new(tmp_path, size=1)

    with pool.acquire(clean_on_release=True) as wd:
        path = wd.path

    # Same directory, this time without cleaning.
    with pool.acquire(timeout=NO_WAIT) as wd:
        assert wd.path == path
        populate(path)
    assert (path / "file.txt").exists()

    # And once more with cleaning: leftovers from the previous user are removed.
    with pool.acquire(timeout=NO_WAIT, clean_on_release=True):
        pass
    assert list(path.iterdir()) == []


def test_clean_removes_symlinks_without_following_them(tmp_path: pathlib.Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    keep = outside / "keep.txt"
    keep.write_text("keep")

    pool = WorkDirPool.new(tmp_path / "pool", size=1)
    wd = pool.acquire(clean_on_release=True)
    path = wd.path
    try:
        (path / "dir_link").symlink_to(outside, target_is_directory=True)
        (path / "file_link").symlink_to(keep)
        (path / "dangling").symlink_to(path / "missing")
    except OSError:
        pytest.skip("symlinks are not available on this platform")

    wd.release()

    assert list(path.iterdir()) == []
    assert keep.read_text() == "keep"


def test_from_restart_looks_up_restart_dir_in_parent(
    tmp_path: pathlib.Path, restart: types.SimpleNamespace
) -> None:
    pool = WorkDirPool.from_restart(tmp_path)
    assert restart.calls == [tmp_path]
    assert pool.base_dir == tmp_path


def test_from_restart_size_one_hands_out_only_the_restart_dir(
    tmp_path: pathlib.Path,
    restart: types.SimpleNamespace,
    created: list[pathlib.Path],
) -> None:
    pool = WorkDirPool.from_restart(tmp_path, size=1)
    wd = pool.acquire(timeout=NO_WAIT)

    assert wd.path == restart.path
    assert created == []
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


def test_from_restart_capacity_includes_the_restart_dir(
    tmp_path: pathlib.Path,
    restart: types.SimpleNamespace,
    created: list[pathlib.Path],
) -> None:
    pool = WorkDirPool.from_restart(tmp_path, size=3)
    held = [pool.acquire(timeout=NO_WAIT) for _ in range(3)]
    paths = {wd.path for wd in held}

    assert len(paths) == 3
    assert restart.path in paths
    assert len(created) == 2
    with pytest.raises(queue.Empty):
        pool.acquire(timeout=NO_WAIT)


@pytest.mark.xfail(
    strict=True,
    reason="restart dir is pushed onto the LIFO stack first, so it comes out last",
)
def test_from_restart_hands_out_restart_dir_first(
    tmp_path: pathlib.Path, restart: types.SimpleNamespace
) -> None:
    pool = WorkDirPool.from_restart(tmp_path, size=3)
    with pool.acquire(timeout=NO_WAIT) as wd:
        assert wd.path == restart.path


def _make_workdir(parent: pathlib.Path, name: str) -> pathlib.Path:
    """Create a dir under parent that matches `find_workdir`'s glob."""
    path = parent / f"20260101_ngen_{name}_worker"
    path.mkdir()
    return path


def test_find_or_create_restart_workdir_creates_fresh_when_parent_empty(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    result = mod.find_or_create_restart_workdir(tmp_path)
    assert result == created[-1]
    assert result.parent == tmp_path


def test_find_or_create_restart_workdir_reuses_lone_existing_workdir(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    existing = _make_workdir(tmp_path, "prior")
    result = mod.find_or_create_restart_workdir(tmp_path)
    assert result == existing
    assert created == []  # nothing new was created


def test_find_or_create_restart_workdir_warns_and_creates_when_ambiguous(
    tmp_path: pathlib.Path, created: list[pathlib.Path]
) -> None:
    _make_workdir(tmp_path, "one")
    _make_workdir(tmp_path, "two")
    with pytest.warns(UserWarning, match="More than one existing workdir"):
        result = mod.find_or_create_restart_workdir(tmp_path)
    assert result == created[-1]
