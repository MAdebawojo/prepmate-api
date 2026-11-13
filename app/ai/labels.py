import uuid


class UnknownLabel(KeyError):
    pass


class LabelMap:
    """Short labels (F1, C1) the model sees, mapped to real database ids."""

    def __init__(self) -> None:
        self._ids: dict[str, uuid.UUID] = {}
        self._counts: dict[str, int] = {}

    def add(self, prefix: str, db_id: uuid.UUID) -> str:
        self._counts[prefix] = self._counts.get(prefix, 0) + 1
        label = f"{prefix}{self._counts[prefix]}"
        self._ids[label] = db_id
        return label

    def has(self, label: str) -> bool:
        return label in self._ids

    def resolve(self, label: str) -> uuid.UUID:
        try:
            return self._ids[label]
        except KeyError:
            raise UnknownLabel(label) from None