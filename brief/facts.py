from dataclasses import dataclass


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
