from dataclasses import dataclass


@dataclass(frozen=True)
class Fact:
    """One number from the source data that the model may cite by id."""

    id: str
    label: str
    value: str
    entity: str
