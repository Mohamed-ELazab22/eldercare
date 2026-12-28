"""The safety check itself: pure functions, no database (FR-040, FR-042; M5 decision 3,
points A and B).

For the proposed medicine and each compared medicine, every pair of ingredients is
looked at once, in this order:
1. the same ingredient in both -> finding `same_ingredient` (source: the catalog);
2. the pair is in the DDInter data -> finding `interaction` with DDInter's level. A pair
   that is in the data is always a finding, whatever the coverage rule says;
3. an ingredient the DDInter data does not know -> gap `ingredient_not_in_source`;
4. otherwise the pair is "covered" when at least one of the two ingredients counts for a
   downloaded group, or has its DDInter 2.0 drug page imported (ADR-035 point 4; see
   `covered_side`): then the data would list an interaction if it had one, so nothing is
   reported ("no findings from the data source", never "safe"). If neither side
   counts -> gap `not_covered`.
A compared medicine without ingredients (free text, or a shared reminder not linked to
the catalog) gives one gap for the whole medicine, and so does a proposed free-text name.

Therapeutic duplication, for two different ingredients (checked after rule 1, and
reported in addition to an interaction of rule 2):
1a. both ingredients are in the same drug class on DDInter's drug pages (each one's own
    page names the class) -> finding `duplication` with DDInter's class name and no
    level. Only ingredients with an imported page have classes, so the absence of this
    finding says nothing (no gap is added for it, as for rule 1).

Recorded allergies (ADR-034), compared with the proposed medicine only, by name:
5. an allergy that names an ingredient of the proposed medicine -> finding `allergy`
   (source: the patient's record), always severity Major, so proceeding needs a reason;
6. an allergy that names no catalog ingredient -> gap `allergy_not_matched` (review it
   manually); it is never taken to mean that the medicine is fine;
7. a free-text proposed medicine cannot be compared -> gap `allergy_not_checked` for each
   matched allergy;
8. without the `medical_records` scope the allergies are not read -> one gap
   `allergies_not_shared`.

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
    # Its DDInter 2.0 drug page is imported, so all its DDInter partners are known (ADR-035).
    full_list_from_page: bool = False

    @property
    def covered_side(self) -> bool:
        """True when DDInter holds this ingredient's full partner list: its drug page is
        imported (ADR-035 point 4), or one of its ATC codes (from the catalog) is in a
        downloaded group AND that group's file holds the full partner list. A code the
        files contradict does not count (point C)."""
        if self.full_list_from_page:
            return True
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
class AllergyInfo:
    """One recorded allergy (ADR-034). `ref` is what the check stores and shows (the
    allergen as written). `ingredient_ids` are the catalog ingredients the allergen
    names (safety/allergies.py); empty means it could not be matched."""

    ref: dict[str, Any]
    allergen: str
    ingredient_ids: frozenset


@dataclass(frozen=True)
class Finding:
    finding_type: str
    proposed_ingredient: str
    existing_ingredient: str
    existing_medication_ref: dict[str, Any]
    severity: str | None
    source: str  # "ddinter", "catalog" or "patient_record" (allergy)
    source_version: str
    drug_class: str | None = None  # duplication only: DDInter's class name


@dataclass
class CheckResult:
    status: str
    findings: list[Finding] = field(default_factory=list)
    gaps: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_major(self) -> bool:
        return any(f.severity == Severity.MAJOR for f in self.findings)


PairLookup = Callable[[Any, Any], str | None]  # (ingredient id, ingredient id) -> severity
# (ingredient id, ingredient id) -> the source version of the row that gave the severity
VersionLookup = Callable[[Any, Any], str | None]
# ingredient id -> {DDInter duplication class name: source version}
ClassLookup = Callable[[Any], dict[str, str]]


def run_check(
    proposed: Medicine,
    compared: Sequence[Medicine],
    severity_of: PairLookup,
    ddinter_version: str,
    catalog_version: str,
    allergies: Sequence[AllergyInfo] = (),
    allergies_available: bool = True,
    version_of: VersionLookup | None = None,
    classes_of: ClassLookup | None = None,
) -> CheckResult:
    """`version_of`, when given, names the source version of each interaction found (a
    DDInter page row and a file row have different versions); otherwise every DDInter
    finding gets `ddinter_version`. `classes_of`, when given, gives each ingredient's
    DDInter duplication classes (rule 1a)."""
    result = CheckResult(status=CheckStatus.NO_FINDINGS)
    if not proposed.mapped:
        result.gaps.append(_gap(proposed.gap_reason, proposed.ref, None))
    _check_allergies(result, proposed, allergies, allergies_available)

    for existing in compared:
        if not existing.mapped:
            result.gaps.append(_gap(existing.gap_reason, proposed.ref, existing.ref))
            continue
        if not proposed.mapped:
            continue  # the proposed medicine's own gap already says it was not checked
        for mine in proposed.ingredients:
            for theirs in existing.ingredients:
                _compare(result, mine, theirs, existing.ref, severity_of, version_of, classes_of)
                _set_versions(result, ddinter_version, catalog_version)

    _set_versions(result, ddinter_version, catalog_version)
    if result.findings:
        result.status = CheckStatus.FINDINGS
    elif result.gaps:
        result.status = CheckStatus.INCOMPLETE
    return result


def _check_allergies(
    result: CheckResult,
    proposed: Medicine,
    allergies: Sequence[AllergyInfo],
    available: bool,
) -> None:
    """Rules 5-8 of the module docstring."""
    if not available:
        result.gaps.append({"reason": "allergies_not_shared"})
        return
    for allergy in allergies:
        if not allergy.ingredient_ids:
            result.gaps.append({"reason": "allergy_not_matched", "allergy": allergy.ref})
        elif not proposed.mapped:
            result.gaps.append({"reason": "allergy_not_checked", "allergy": allergy.ref})
        else:
            for mine in proposed.ingredients:
                if mine.id in allergy.ingredient_ids:
                    result.findings.append(
                        Finding(
                            FindingType.ALLERGY,
                            mine.name,
                            allergy.allergen,  # as written in the patient's record
                            allergy.ref,
                            Severity.MAJOR,
                            "patient_record",
                            "",
                        )
                    )


def _compare(
    result, mine, theirs, existing_ref, severity_of, version_of=None, classes_of=None
) -> None:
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
    if classes_of is not None:
        mine_classes, their_classes = classes_of(mine.id), classes_of(theirs.id)
        for drug_class in sorted(set(mine_classes) & set(their_classes)):
            result.findings.append(
                Finding(
                    FindingType.DUPLICATION,
                    mine.name,
                    theirs.name,
                    existing_ref,
                    None,
                    "ddinter",
                    mine_classes[drug_class],
                    drug_class,
                )
            )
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
                (version_of(mine.id, theirs.id) if version_of else None) or "",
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
    """Fill in the source version of findings added since the last call. An allergy
    finding gets the catalog version: the match is against catalog ingredient names."""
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
