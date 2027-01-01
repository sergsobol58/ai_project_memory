"""Background work: a persistent queue with retries, run by one or more processes."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from threading import Event
from typing import Protocol

from devbrain.application.ports import Clock

MAX_ATTEMPTS = 5
LEASE = timedelta(minutes=15)
_FIRST_RETRY = timedelta(minutes=1)
_POLL_SECONDS = 30


class JobKind(StrEnum):
    EMBED = "embed"
    CHECK_FILES = "check_files"
    SCAN_DOCUMENTS = "scan_documents"
    CLEAN_UP = "clean_up"


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    kind: JobKind
    attempts: int


@dataclass(frozen=True, slots=True)
class JobRecord:
    kind: str
    status: str
    attempts: int
    result: str
    updated_at: datetime


class JobQueue(Protocol):
    def enqueue(self, kind: JobKind, now: datetime) -> bool:
        """Add a job; False when one of this kind is already waiting or running."""

    def claim(self, now: datetime, lease_until: datetime) -> Job | None:
        """Take the next due job, including one whose worker died and let its lease run out."""

    def finish(self, job: Job, result: str, now: datetime) -> None: ...

    def fail(self, job: Job, error: str, retry_at: datetime | None, now: datetime) -> None: ...

    def last_end(self, kind: JobKind) -> datetime | None: ...

    def recent(self, limit: int) -> Sequence[JobRecord]: ...


Cancelled = Callable[[], bool]
Handler = Callable[[Cancelled], str]


@dataclass(frozen=True, slots=True)
class JobResult:
    kind: JobKind
    succeeded: bool
    message: str


class JobRunner:
    """Runs one job at a time. Handlers must be safe to repeat."""

    def __init__(self, queue: JobQueue, handlers: Mapping[JobKind, Handler], clock: Clock) -> None:
        self._queue = queue
        self._handlers = handlers
        self._clock = clock

    def schedule(self, interval: timedelta) -> None:
        """Queue every kind of work whose last run is older than the interval."""
        now = self._clock.now()
        for kind in self._handlers:
            last = self._queue.last_end(kind)
            if last is None or now - last >= interval:
                self._queue.enqueue(kind, now)

    def run_due(self, stop: Event | None = None) -> list[JobResult]:
        stop = stop or Event()
        results = []
        while not stop.is_set():
            now = self._clock.now()
            job = self._queue.claim(now, now + LEASE)
            if job is None:
                break
            results.append(self._run(job, stop))
        return results

    def run_until(
        self, stop: Event, interval: timedelta, report: Callable[[JobResult], None]
    ) -> None:
        while not stop.is_set():
            self.schedule(interval)
            for result in self.run_due(stop):
                report(result)
            stop.wait(_POLL_SECONDS)

    def _run(self, job: Job, stop: Event) -> JobResult:
        try:
            handler = self._handlers.get(job.kind)
            message = handler(stop.is_set) if handler else "not enabled here"
        except Exception as error:  # any failure is recorded and retried, none stops the worker
            message = f"{type(error).__name__}: {error}"
            now = self._clock.now()
            again = job.attempts < MAX_ATTEMPTS
            retry_at = now + _FIRST_RETRY * 2 ** (job.attempts - 1) if again else None
            self._queue.fail(job, message, retry_at, now)
            return JobResult(job.kind, False, message)
        self._queue.finish(job, message, self._clock.now())
        return JobResult(job.kind, True, message)
