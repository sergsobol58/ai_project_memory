"""Turns project documents into memory candidates, reading only files that changed."""

from collections.abc import Sequence
from dataclasses import dataclass

from devbrain.application.extraction import extract
from devbrain.application.memories import MemoryService, NewMemory
from devbrain.application.ports import DocumentIndex, ProjectDocuments
from devbrain.application.review import ReviewService
from devbrain.domain.memory import MemoryStatus


@dataclass(frozen=True, slots=True)
class ScanReport:
    files: int
    added: int
    updated: int


class DocumentScanner:
    def __init__(
        self,
        memories: MemoryService,
        review: ReviewService,
        documents: ProjectDocuments,
        index: DocumentIndex,
        patterns: Sequence[str],
    ) -> None:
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
        return ScanReport(files, added, updated)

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
