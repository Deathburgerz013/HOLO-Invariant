"""Bounded, immutable input for the offline hardware calculators."""

from dataclasses import dataclass
import hashlib
from pathlib import Path


_LIMIT = 1024 * 1024


@dataclass(frozen=True)
class SavedReport:
    raw: bytes

    def __post_init__(self):
        if type(self.raw) is not bytes or len(self.raw) > _LIMIT:
            raise ValueError("invalid hardware report size or content type")

    @classmethod
    def capture(cls, source):
        if isinstance(source, cls):
            return source
        with Path(source).open("rb") as stream:
            return cls(stream.read(_LIMIT + 1))

    @property
    def sha256(self):
        return hashlib.sha256(self.raw).hexdigest()
