from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest

from devbrain.application.jobs import LEASE, MAX_ATTEMPTS, Handler, JobKind, JobRunner
from devbrain.application.memories import NewMemory
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.memory import MemoryStatus, SourceType

HOUR = timedelta(hours=1)
KIND = JobKind.CHECK_FILES
Git = Callable[..., None]


class ManualClock:
    def __init__(self) -> None:
        self.time = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self) -> datetime:
        return self.time


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


def runner(workspace: Workspace, clock: ManualClock, handler: Handler) -> JobRunner:
    return JobRunner(workspace.jobs, {KIND: handler}, clock)


def test_work_repeats_after_the_interval_only(workspace: Workspace, clock: ManualClock) -> None:
    calls: list[int] = []

    def handler(_: Callable[[], bool]) -> str:
        calls.append(1)
        return "ok"

    jobs = runner(workspace, clock, handler)
    for expected, step in ((1, timedelta(0)), (1, HOUR / 2), (2, HOUR / 2)):
        clock.time += step
        jobs.schedule(HOUR)
        jobs.run_due()
        assert len(calls) == expected


def test_failures_are_retried_with_growing_delays(workspace: Workspace, clock: ManualClock) -> None:
    def broken(_: Callable[[], bool]) -> str:
        raise RuntimeError("no luck")

    jobs = runner(workspace, clock, broken)
    jobs.schedule(HOUR)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        [result] = jobs.run_due()
        assert not result.succeeded
        [record] = workspace.jobs.recent(5)
        assert (record.attempts, record.result) == (attempt, "RuntimeError: no luck")
        assert jobs.run_due() == []
        clock.time += timedelta(minutes=2 ** (attempt - 1))
    assert record.status == "failed"
    assert jobs.run_due() == []


def test_job_of_a_dead_worker_is_taken_over(workspace: Workspace, clock: ManualClock) -> None:
    queue = workspace.jobs
    assert queue.enqueue(KIND, clock.time)
    assert not queue.enqueue(KIND, clock.time)
    lost = queue.claim(clock.time, clock.time + LEASE)
    assert lost is not None
    assert queue.claim(clock.time, clock.time + LEASE) is None
    clock.time += LEASE + timedelta(seconds=1)
    taken = queue.claim(clock.time, clock.time + LEASE)
    assert taken is not None
    queue.finish(lost, "too late", clock.time)
    assert queue.recent(1)[0].status == "running"
    queue.finish(taken, "ok", clock.time)
    assert (queue.recent(1)[0].status, queue.recent(1)[0].result) == ("done", "ok")


def test_parallel_workers_never_share_a_job(workspace: Workspace, clock: ManualClock) -> None:
    for kind in JobKind:
        workspace.jobs.enqueue(kind, clock.time)
    with ThreadPoolExecutor(8) as pool:
        claims = list(
            pool.map(lambda _: workspace.jobs.claim(clock.time, clock.time + LEASE), range(8))
        )
    taken = [job.kind for job in claims if job]
    assert sorted(taken) == sorted(JobKind)


def test_stop_ends_the_loop(workspace: Workspace, clock: ManualClock) -> None:
    stop = Event()

    def handler(cancelled: Callable[[], bool]) -> str:
        stop.set()
        return f"cancelled: {cancelled()}"

    messages: list[str] = []
    runner(workspace, clock, handler).run_until(
        stop, HOUR, lambda result: messages.append(result.message)
    )
    assert messages == ["cancelled: True"]


def test_scan_reads_changed_documents_only(workspace: Workspace) -> None:
    root = workspace.project.root
    (root / "docs").mkdir()
    file = root / "docs" / "rules.md"
    file.write_text("## Constraints\niOS 16\n")
    (root / "docs" / "private.md").write_text("## Constraints\nhidden\n")
    (root / ".devbrainignore").write_text("# comment\ndocs/private.md\n")
    first = workspace.scanner.scan()
    assert (first.files, first.added, first.updated) == (1, 1, 0)
    assert workspace.scanner.scan().files == 0
    file.write_text("## Constraints\niOS 17\n")
    second = workspace.scanner.scan()
    assert (second.files, second.added, second.updated) == (1, 0, 1)
    [memory] = workspace.memories.find()
    assert (memory.content, memory.status) == ("iOS 17", MemoryStatus.CANDIDATE)


def test_scan_respects_human_decisions(workspace: Workspace) -> None:
    file = workspace.project.root / "README.md"
    file.write_text("## Constraints\nA\n\n## Decision log\nB\n")
    workspace.scanner.scan()
    kept, dropped = sorted(workspace.memories.find(), key=lambda memory: memory.content)
    workspace.memories.verify(kept.id)
    workspace.memories.delete(dropped.id)
    file.write_text("## Constraints\nA changed\n\n## Decision log\nB\n")
    report = workspace.scanner.scan()
    assert (report.added, report.updated) == (1, 0)
    assert workspace.memories.get(kept.id).content == "A"
    assert workspace.memories.get(dropped.id).status is MemoryStatus.DELETED


@pytest.fixture
def repository(application: Application, tmp_path: Path, git: Git) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    (root / "Old.swift").write_text("class Flow {}\n" * 5)
    (root / ".gitignore").write_text("ignored.md\n")
    (root / "ignored.md").write_text("## Constraints\nsecret\n")
    git(root, "add", ".")
    git(root, "commit", "-m", "first")
    application.projects.initialize(root)
    return root


def remember_file(workspace: Workspace) -> str:
    new = NewMemory("Flow", "x", source_type=SourceType.USER_CONFIRMED, related_files=["Old.swift"])
    memory = workspace.memories.remember(new, verified=True).memory
    workspace.review.track_files(memory)
    return memory.id


def test_moved_file_does_not_make_memory_stale(
    application: Application, repository: Path, git: Git
) -> None:
    workspace = application.open(repository)
    memory_id = remember_file(workspace)
    for name in ("Middle.swift", "New.swift"):
        source = "Old.swift" if name == "Middle.swift" else "Middle.swift"
        git(repository, "mv", source, name)
        git(repository, "commit", "-m", f"move to {name}")
    [item] = workspace.review.check_files()
    assert (item.marked, item.reason) == (False, "file moved: Old.swift -> New.swift")
    (repository / "New.swift").write_text("something else")
    [item] = workspace.review.check_files()
    assert item.marked
    assert workspace.memories.get(memory_id).status is MemoryStatus.STALE


def test_worker_leaves_feature_branches_alone(
    application: Application, repository: Path, git: Git
) -> None:
    workspace = application.open(repository)
    memory_id = remember_file(workspace)
    git(repository, "checkout", "-b", "experiment")
    (repository / "Old.swift").unlink()
    jobs = application.worker(repository)
    jobs.schedule(timedelta(0))
    assert [r.message for r in jobs.run_due()] == ["skipped on branch experiment"]
    assert workspace.memories.get(memory_id).status is MemoryStatus.ACTIVE
    git(repository, "checkout", "-f", "main")
    (repository / "Old.swift").unlink()
    jobs.schedule(timedelta(0))
    assert [r.message for r in jobs.run_due()] == ["1 marked stale, 0 worth a look"]


def test_automatic_extraction_is_off_until_enabled(
    application: Application, repository: Path
) -> None:
    (repository / "README.md").write_text("## Constraints\niOS 16\n")
    (repository / ".devbrain").mkdir()
    settings = repository / ".devbrain" / "config.toml"
    settings.write_text('[memory]\ndocuments = ["*.md", ".env"]\n')
    (repository / ".env").write_text("## Constraints\nPASSWORD\n")

    def kinds() -> set[JobKind]:
        jobs = application.worker(repository)
        jobs.schedule(timedelta(0))
        return {result.kind for result in jobs.run_due()}

    assert kinds() == {JobKind.CHECK_FILES}
    settings.write_text(settings.read_text() + "auto_extract = true\n")
    assert kinds() == {JobKind.CHECK_FILES, JobKind.SCAN_DOCUMENTS}
    assert [m.content for m in application.open(repository).memories.find()] == ["iOS 16"]
