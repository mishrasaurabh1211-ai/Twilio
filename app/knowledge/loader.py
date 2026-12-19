from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set, Union

from pydantic import BaseModel, Field, HttpUrl, model_validator

# Allowed comparison operators for atomic eligibility rules (no Python eval)
ALLOWED_OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in"}

# Allowed profile slot fields (expand here as new verified schemes require fields)
ALLOWED_FIELDS = {
    "age",
    "annual_family_income",
    "state",
    "district",
    "gender",
    "category",
    "student",
    "occupation",
    "rural_urban",
    "disability",
    "bpl_card",
}

VerificationStatus = Literal["verified", "verified_for_test_only", "unverified"]
ApplicationStatus = Literal["open", "closed", "rolling", "unknown"]


class AtomicRule(BaseModel):
    id: str
    field: str
    op: str
    value: Any
    evidence_ref: str

    @model_validator(mode="after")
    def validate_rule(self) -> "AtomicRule":
        if self.op not in ALLOWED_OPS:
            raise ValueError(f"Unsupported operator '{self.op}' in rule '{self.id}'. Allowed: {sorted(ALLOWED_OPS)}")
        if self.field not in ALLOWED_FIELDS:
            raise ValueError(f"Unknown field '{self.field}' in rule '{self.id}'. Allowed: {sorted(ALLOWED_FIELDS)}")
        if not self.evidence_ref or not self.evidence_ref.strip():
            raise ValueError(f"Rule '{self.id}' is missing a required 'evidence_ref'.")
        return self


class RuleGroup(BaseModel):
    all: Optional[List[RuleNode]] = None
    any: Optional[List[RuleNode]] = None
    not_: Optional[RuleNode] = Field(default=None, alias="not")

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def check_single_operator(self) -> "RuleGroup":
        populated = sum(x is not None for x in (self.all, self.any, self.not_))
        if populated != 1:
            raise ValueError("Each rule group must define exactly one of 'all', 'any', or 'not'.")
        return self


RuleNode = Union[AtomicRule, RuleGroup]
RuleGroup.model_rebuild()


class Documents(BaseModel):
    mandatory: List[str] = Field(default_factory=list)
    optional: List[str] = Field(default_factory=list)


class OfflineStep(BaseModel):
    office_type: str
    jurisdiction: str
    procedure: str


class SourceRef(BaseModel):
    ref_id: str
    title: str
    url: HttpUrl
    section_or_page: Optional[str] = None


class SchemeRecord(BaseModel):
    id: str
    version: str
    jurisdiction: str
    category: str
    localized_names: Dict[str, str]
    aliases: List[str] = Field(default_factory=list)
    benefits_summary: str
    verification_status: VerificationStatus
    application_status: ApplicationStatus = "unknown"
    deadline: Optional[str] = None
    eligibility: RuleNode
    documents: Documents = Field(default_factory=Documents)
    application_link: Optional[HttpUrl] = None
    offline_steps: List[OfflineStep] = Field(default_factory=list)
    sources: List[SourceRef] = Field(default_factory=list)
    last_verified: Optional[str] = None

    @model_validator(mode="after")
    def validate_evidence_refs(self) -> "SchemeRecord":
        source_ids: Set[str] = {s.ref_id for s in self.sources}
        missing_refs: Set[str] = set()

        def _collect(node: RuleNode) -> None:
            if isinstance(node, AtomicRule):
                if node.evidence_ref not in source_ids:
                    missing_refs.add(node.evidence_ref)
            else:
                if node.all:
                    for child in node.all:
                        _collect(child)
                if node.any:
                    for child in node.any:
                        _collect(child)
                if node.not_:
                    _collect(node.not_)

        _collect(self.eligibility)
        if missing_refs:
            raise ValueError(
                f"Scheme '{self.id}' references missing source ref_id(s): {sorted(missing_refs)}"
            )
        return self


def load_registry(
    schemes_dir: str | Path = "data/schemes",
    *,
    allow_test_only: bool = False,
) -> Dict[str, SchemeRecord]:
    """Load and validate all scheme JSON files from schemes_dir."""
    directory = Path(schemes_dir)
    if not directory.exists():
        raise FileNotFoundError(f"Schemes directory not found: {directory}")

    registry: Dict[str, SchemeRecord] = {}
    for path in sorted(directory.glob("*.json")):
        if path.name == "source_audit_manifest.json":
            continue
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        record = SchemeRecord.model_validate(raw)

        if not allow_test_only and record.verification_status == "verified_for_test_only":
            continue

        if record.id in registry:
            raise ValueError(f"Duplicate scheme id '{record.id}' found in {path.name}")
        registry[record.id] = record

    return registry


def get_scheme(
    scheme_id: str,
    registry: Dict[str, SchemeRecord],
) -> Dict[str, Any]:
    """Shared service contract: curated ID -> versioned scheme detail or structured not-found error."""
    record = registry.get(scheme_id)
    if record is None:
        return {
            "ok": False,
            "error_code": "SCHEME_NOT_FOUND",
            "message": f"Scheme '{scheme_id}' is not in the curated registry.",
        }
    return {
        "ok": True,
        "scheme": record.model_dump(mode="json", by_alias=True),
    }

