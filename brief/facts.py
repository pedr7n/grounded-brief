from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Fact:
    """One value from the source data that the model may cite by id.

    The id prefix says what kind of value it is: f = number, a = name (asset or
    benchmark), p = period. entity is the entity the value belongs to, or None when it
    describes the whole portfolio and any sentence may cite it. source says where the
    value came from in the input, or how it was computed, for the audit trail. required
    facts must be cited somewhere in the text, so the model cannot leave them out.
    """

    id: str
    label: str
    value: str
    entity: str | None
    source: str = ""
    required: bool = False


@dataclass(frozen=True)
class Rankings:
    """Per-entity values that claims like "the largest contribution" are checked against.

    values maps a measure to each entity's value: {"contribution": {"Renda Fixa": 1.44, ...}}.
    """

    values: dict[str, dict[str, float]]

    def is_extreme(self, measure: str, entity: str, side: Literal["top", "bottom"]) -> bool:
        by_entity = self.values.get(measure, {})
        if entity not in by_entity:
            return True  # nothing to compare against
        target = max(by_entity.values()) if side == "top" else min(by_entity.values())
        return by_entity[entity] == target


@dataclass(frozen=True)
class BenchmarkGap:
    """Portfolio return minus benchmark return, in percentage points, to check "above/below" claims."""

    name: str
    quarter: float
    year: float
