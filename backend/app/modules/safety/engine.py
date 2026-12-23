"""The safety check itself: pure functions, no database (FR-040, FR-042; M5 decision 3,
points A and B).

For the proposed medicine and each compared medicine, every pair of ingredients is
looked at once, in this order:
1. the same ingredient in both -> finding `same_ingredient` (source: the catalog);
2. the pair is in the DDInter data -> finding `interaction` with DDInter's level. A pair
   that is in the data is always a finding, whatever the coverage rule says;
3. an ingredient the DDInter data does not know -> gap `ingredient_not_in_source`;
4. otherwise the pair is "covered" when at least one of the two ingredients counts for a
   downloaded group (see `covered_side`): then the data would list an interaction if it
   had one, so nothing is reported. If neither counts -> gap `not_covered`.
A compared medicine without ingredients (free text, or a shared reminder not linked to
the catalog) gives one gap for the whole medicine, and so does a proposed free-text name.

Status (point A): `findings` if there is any finding, else `incomplete` if there is any
gap, else `no_findings`. Gaps are always listed too, whatever the status.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.modules.safety.models import DOWNLOADED_GROUPS, CheckStatus, FindingType, Severity


@dataclass(frozen=True)
class IngredientInfo:
    id: Any
    name: str
    in_source: bool  # has a DDInter id in the current import
    atc_codes: tuple[str, ...] = ()
    full_list_groups: tuple[str, ...] = ()

    @property
    def covered_side(self) -> bool:
        """True when this ingredient counts for a downloaded group: one of its ATC codes
        (from the catalog) is in a downloaded group, AND that group's file holds the
        ingredient's full partner list. A code the files contradict does not count
        (point C)."""
        claimed = {code[0] for code in self.atc_codes} & DOWNLOADED_GROUPS
        return bool(claimed & set(self.full_list_groups))


@dataclass(frozen=True)
class Medicine:
    """A medicine as shown to the doctor. `ref` holds the minimum fields stored with the
    check (NFR-009). `ingredients` is empty when the medicine is not linked to the
    catalog; `gap_reason` then says why."""

    ref: dict[str, Any]
    ingredients: tuple[IngredientInfo, ...]
    gap_reason: str = "unmapped_medication"  # or "unlinked_shared_reminder"

    @property
    def mapped(self) -> bool:
        return bool(self.ingredients)


@dataclass(frozen=True)
class Finding:
    finding_type: str
    proposed_ingredient: str
    existing_ingredient: str
    existing_medication_ref: dict[str, Any]
    severity: str | None
    source: str  # "ddinter" or "catalog"
    source_version: str


@dataclass
class CheckResult:
    status: str
    findings: list[Finding] = field(default_factory=list)
    gaps: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_major(self) -> bool:
        return any(f.severity == Severity.MAJOR for f in self.findings)


PairLookup = Callable[[Any, Any], str | None]  # (ingredient id, ingredient id) -> severity


def run_check(
    proposed: Medicine,
    compared: Sequence[Medicine],
    severity_of: PairLookup,
    ddinter_version: str,
    catalog_version: str,
) -> CheckResult:
    result = CheckResult(status=CheckStatus.NO_FINDINGS)
    if not proposed.mapped:
        result.gaps.append(_gap(proposed.gap_reason, proposed.ref, None))

    for existing in compared:
        if not existing.mapped:
            result.gaps.append(_gap(existing.gap_reason, proposed.ref, existing.ref))
            continue
        if not proposed.mapped:
            continue  # the proposed medicine's own gap already says it was not checked
        for mine in proposed.ingredients:
            for theirs in existing.ingredients:
                _compare(result, mine, theirs, existing.ref, severity_of)
                _set_versions(result, ddinter_version, catalog_version)

    if result.findings:
        result.status = CheckStatus.FINDINGS
    elif result.gaps:
        result.status = CheckStatus.INCOMPLETE
    return result


def _compare(result, mine, theirs, existing_ref, severity_of) -> None:
    if mine.id == theirs.id:
        result.findings.append(
            Finding(
                FindingType.SAME_INGREDIENT,
                mine.name,
                theirs.name,
                existing_ref,
                None,
                "catalog",
                "",
            )
        )
        return
    severity = severity_of(mine.id, theirs.id)
    if severity is not None:
        result.findings.append(
            Finding(
                FindingType.INTERACTION,
                mine.name,
                theirs.name,
                existing_ref,
                str(severity),
                "ddinter",
                "",
            )
        )
        return
    if not (mine.in_source and theirs.in_source):
        missing = [i.name for i in (mine, theirs) if not i.in_source]
        result.gaps.append(
            {
                **_gap("ingredient_not_in_source", None, existing_ref),
                **_pair(mine, theirs),
                "missing": missing,
            }
        )
        return
    if not (mine.covered_side or theirs.covered_side):
        result.gaps.append({**_gap("not_covered", None, existing_ref), **_pair(mine, theirs)})


def _set_versions(result: CheckResult, ddinter_version: str, catalog_version: str) -> None:
    """Fill in the source version of findings added since the last call."""
    for index, finding in enumerate(result.findings):
        if not finding.source_version:
            version = ddinter_version if finding.source == "ddinter" else catalog_version
            result.findings[index] = Finding(**{**finding.__dict__, "source_version": version})


def _gap(reason: str, proposed_ref: dict | None, existing_ref: dict | None) -> dict[str, Any]:
    gap: dict[str, Any] = {"reason": reason}
    if proposed_ref is not None:
        gap["proposed"] = proposed_ref
    if existing_ref is not None:
        gap["existing"] = existing_ref
    return gap


def _pair(mine: IngredientInfo, theirs: IngredientInfo) -> dict[str, str]:
    return {"proposed_ingredient": mine.name, "existing_ingredient": theirs.name}
