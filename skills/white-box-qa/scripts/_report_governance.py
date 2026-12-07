#!/usr/bin/env python3
"""Build the governance metadata block for the White-Box QA PDFs (SP-2C).

The orchestrator collects these fields at runtime through the question channel (the
agent's only user channel) and persists the answers under
``metadata.json``'s ``governance`` namespace through ``set_governance.py``.
``_report_data.collect()`` then surfaces that namespace and this module turns it
into the inspectable cover/document-control block.

Honest placeholders (CA-61, YAGNI non-objective "no invented governance"): any
field the user did not answer becomes ``{{Label}}`` and is flagged
``is_placeholder`` so the renderer shows an editable gap instead of a fake value.
Carries only free-text strings — no code, no evidence — so it is safe in BOTH
the managerial and technical models.

Pure functions, no I/O, no ReportLab.
"""

# Canonical governance / cover fields (key -> human label), in cover order.
# Drives BOTH the cover page and §1 "Controle do Documento". The cover is a
# MANDATORY part of the report: a produced PDF must show every field filled,
# derived, or an explicit "Não aplicável" — never empty, never a raw {{...}}.
GOVERNANCE_FIELDS = (
    ("report_id", "ID do relatório"),
    ("product_squad", "Produto/Squad"),
    ("qa_responsible", "Responsável QA"),
    ("classification", "Classificação"),
    ("sprint_release", "Sprint/Release"),
    ("target_environment", "Ambiente avaliado"),
    ("assessment_objective", "Objetivo da avaliação"),
    ("expected_decision", "Decisão esperada"),
    ("approvers", "Aprovadores"),
    ("period", "Período avaliado"),
    ("report_date", "Data do relatório"),
)

# Cover-field tiers (the mandatory-cover contract):
# - DERIVABLE: auto-filled from run metadata (project + timestamp). Traceable,
#   never asked, never blocks — derived deterministically, never invented.
# - ALWAYS_REQUIRED: must be collected (question channel) for ANY report; blocks F6.
# - MANAGERIAL_REQUIRED: additionally required when the managerial report is built
#   (decision context for PO/SM); blocks F6 only when the managerial profile runs.
# - NA_ALLOWED: must be present, but an explicit "Não aplicável" is a valid answer
#   (never a silent empty/placeholder).
DERIVABLE_FIELDS = frozenset({"report_id", "report_date", "period"})
ALWAYS_REQUIRED = frozenset({"product_squad", "qa_responsible",
                             "classification", "assessment_objective"})
MANAGERIAL_REQUIRED = frozenset({"sprint_release", "approvers", "expected_decision"})
NA_ALLOWED = frozenset({"target_environment"})

# Back-compat alias: the always-on required minimum (profile-agnostic callers).
REQUIRED_FIELDS = ALWAYS_REQUIRED


def _answered(value: object) -> bool:
    """Only a non-empty (after-strip) string counts as answered."""
    return isinstance(value, str) and value.strip() != ""


def _is_required(key: str) -> bool:
    """Whether a cover field must be collected (everything except the derivables)."""
    return key not in DERIVABLE_FIELDS


def required_for(profiles: object) -> frozenset:
    """The cover fields that must be present for the given build profiles.

    ALWAYS_REQUIRED + NA_ALLOWED for every report; the managerial-only fields are
    added when the managerial report is among ``profiles`` (default: assume it is,
    the strictest contract). Derivable fields are never in the set.
    """
    profiles = profiles if isinstance(profiles, (list, tuple, set, frozenset)) else ("managerial",)
    required = ALWAYS_REQUIRED | NA_ALLOWED
    if "managerial" in profiles:
        required = required | MANAGERIAL_REQUIRED
    return required


def missing_required(answers: object, profiles: object = ("managerial",)) -> list[str]:
    """Cover fields with no non-empty answer for ``profiles``, canonical order.

    ``answers`` should already carry the derivable fields (call
    ``derive_cover_fields`` first); a non-dict yields every required key, never
    raising. An empty list means the mandatory cover is complete.

    Example:
        >>> missing_required({"product_squad": "Pay", "qa_responsible": "Ana"},
        ...                  profiles=("technical",))  # doctest: +ELLIPSIS
        ['classification', 'assessment_objective', 'target_environment']
    """
    answers = answers if isinstance(answers, dict) else {}
    required = required_for(profiles)
    return [key for key, _label in GOVERNANCE_FIELDS
            if key in required and not _answered(answers.get(key))]


def _iso_date(timestamp: str) -> "str | None":
    """Map a run timestamp ``YYYYMMDD-HHMMSS`` to ``YYYY-MM-DD`` (None if unparseable)."""
    digits = timestamp[:8]
    if len(digits) == 8 and digits.isdigit():
        return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}"
    return None


def derive_cover_fields(answers: object, run_meta: object) -> dict:
    """Fill the DERIVABLE cover fields from run metadata when not answered.

    Deterministic and traceable — derived purely from the project name and the
    run timestamp, never invented: ``report_id = <project>-<timestamp>``,
    ``report_date``/``period`` = the run date (single execution day). A
    user-supplied value always wins. Returns a new dict (input untouched).
    """
    answers = dict(answers) if isinstance(answers, dict) else {}
    meta = run_meta if isinstance(run_meta, dict) else {}
    project = str(meta.get("project") or "").strip()
    timestamp = str(meta.get("timestamp") or "").strip()
    date = _iso_date(timestamp)
    derived = {
        "report_id": f"{project}-{timestamp}" if project and timestamp else None,
        "report_date": date,
        "period": date,
    }
    for key, value in derived.items():
        if value and not _answered(answers.get(key)):
            answers[key] = value
    return answers


def _placeholder(label: str) -> str:
    """The honest editable gap shown when a field was not answered."""
    return "{{" + label + "}}"


def _field(key: str, label: str, answers: dict) -> dict:
    """One governance row: the answered value, or a flagged placeholder.

    Only a non-empty string counts as answered; None/blank/non-string degrade to
    the placeholder so a half-filled collection never leaks a fake value.
    ``required`` is every cover field except the auto-derived ones.
    """
    value = answers.get(key)
    answered = _answered(value)
    return {
        "key": key,
        "label": label,
        "value": value.strip() if answered else _placeholder(label),
        "is_placeholder": not answered,
        "required": _is_required(key),
    }


def build_governance(answers: object, run_meta: object = None) -> dict:
    """Map collected answers to the governance block (unanswered -> placeholder).

    ``answers`` is whatever ``collect()`` surfaced for ``metadata.governance``;
    a non-dict (absent/malformed) is treated as no answers, never raising. When
    ``run_meta`` is given, the DERIVABLE cover fields are auto-filled first so the
    cover shows a real id/date/period instead of a placeholder.

    Example:
        >>> build_governance({"qa_responsible": "Ana"})["complete"]
        False
    """
    answers = derive_cover_fields(answers, run_meta)
    fields = [_field(key, label, answers) for key, label in GOVERNANCE_FIELDS]
    return {
        "fields": fields,
        "complete": all(not f["is_placeholder"] for f in fields),
        "required_complete": not missing_required(answers),
    }
