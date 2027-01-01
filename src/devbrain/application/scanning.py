"""Turns project documents into memory candidates, reading only files that changed."""

from collections.abc import Sequence
from dataclasses import dataclass

from devbrain.application.extraction import extract, extract_commit
from devbrain.application.memories import MemoryService, NewMemory
from devbrain.application.ports import DocumentIndex, ProjectDocuments, ProjectHistory
from devbrain.application.review import ReviewService
from devbrain.domain.memory import MemoryStatus

# The place of the last commit read, among the hashes of documents.
_COMMITS = ":commits"


@dataclass(frozen=True, slots=True)
class ScanReport:
    files: int
    added: int
    updated: int
    commits: int = 0


class DocumentScanner:
    def __init__(
        self,
        memories: MemoryService,
        review: ReviewService,
        documents: ProjectDocuments,
        index: DocumentIndex,
        patterns: Sequence[str],
        history: ProjectHistory | None = None,
    ) -> None:
        self._history = history
        self._memories = memories
        self._review = review
        self._documents = documents
        self._index = index
        self._patterns = patterns

    def scan(self) -> ScanReport:
        files = added = updated = 0
        known = self._index.all()
        for path in self._documents.find(self._patterns):
            digest = self._documents.fingerprint(path)
            text = self._documents.read(path)
            if digest is None or text is None or known.get(path) == digest:
                continue
            files += 1
            for new in extract(text, path):
                if self._memories.contains(new):
                    continue
                if self._refresh(new):
                    updated += 1
                else:
                    self._review.after_change(self._memories.remember(new).memory)
                    added += 1
            # Last, so that an interrupted file is read again; known texts are skipped then.
            self._index.store(path, digest)
        commits, from_commits = self._scan_commits(known.get(_COMMITS))
        return ScanReport(files, added + from_commits, updated, commits)

    def commit_candidates(self, limit: int) -> list[NewMemory]:
        """What the latest commits hold, without saving it."""
        commits = self._history.commits()[-limit:] if self._history else []
        return [new for commit in commits for new in extract_commit(commit)]

    def _scan_commits(self, last: str | None) -> tuple[int, int]:
        commits = self._history.commits(last) if self._history else []
        added = 0
        for new in (new for commit in commits for new in extract_commit(commit)):
            if not self._memories.contains(new):
                self._review.after_change(self._memories.remember(new).memory)
                added += 1
        if commits:
            self._index.store(_COMMITS, commits[-1].id)
        return len(commits), added

    def _refresh(self, new: NewMemory) -> bool:
        """Update the candidate of an edited section. Anything reviewed is left alone."""
        for old in self._memories.find_by_reference(new.related_files, (), 100):
            same = (old.source_reference, old.title, old.type) == (
                new.source_reference,
                new.title,
                new.type,
            )
            if same and old.status is MemoryStatus.CANDIDATE and not old.verified:
                changes = {"content": new.content, "details": dict(new.details)}
                self._review.after_change(
                    self._memories.update(old.id, changes, old.version).memory
                )
                return True
        return False
