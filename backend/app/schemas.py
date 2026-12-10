"""Pydantic request/response schemas with strict validation."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .models import (
    COMPONENT_STATUSES,
    COMPONENT_TYPES,
    CRITICALITIES,
    DEPENDENCY_POLICIES,
)

Criticality = Literal["low", "medium", "high", "critical"]
Policy = Literal["ALL_REQUIRED", "ANY_REQUIRED", "OPTIONAL", "CUSTOM_THRESHOLD"]


def _clean_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        value = tag.strip()
        if not value:
            continue
        if len(value) > 40:
            raise ValueError("Tags must be 40 characters or fewer.")
        if value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > 20:
        raise ValueError("A component can have at most 20 tags.")
    return cleaned


class ComponentBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    type: str = Field(default="application")
    status: str = Field(default="healthy")
    criticality: str = Field(default="medium")
    owner: str = Field(default="", max_length=120)
    tags: list[str] = Field(default_factory=list)
    cost_per_month: float = Field(default=0.0, ge=0)
    on_call_team: str = Field(default="", max_length=120)
    escalation: str = Field(default="", max_length=240)
    business_impact: str = Field(default="", max_length=120)
    slo_target: float = Field(default=99.9, ge=0, le=100)

    @field_validator("name", "owner", "description")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("type")
    @classmethod
    def _type(cls, value: str) -> str:
        if value not in COMPONENT_TYPES:
            raise ValueError(f"Unsupported component type. Allowed: {', '.join(COMPONENT_TYPES)}")
        return value

    @field_validator("status")
    @classmethod
    def _status(cls, value: str) -> str:
        if value not in COMPONENT_STATUSES:
            raise ValueError(f"Unsupported status. Allowed: {', '.join(COMPONENT_STATUSES)}")
        return value

    @field_validator("criticality")
    @classmethod
    def _criticality(cls, value: str) -> str:
        if value not in CRITICALITIES:
            raise ValueError(f"Unsupported criticality. Allowed: {', '.join(CRITICALITIES)}")
        return value

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        return _clean_tags(value)


class ComponentCreate(ComponentBase):
    environment_id: str


class ComponentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    type: str | None = None
    status: str | None = None
    criticality: str | None = None
    owner: str | None = Field(default=None, max_length=120)
    tags: list[str] | None = None
    cost_per_month: float | None = Field(default=None, ge=0)
    on_call_team: str | None = Field(default=None, max_length=120)
    escalation: str | None = Field(default=None, max_length=240)
    business_impact: str | None = Field(default=None, max_length=120)
    slo_target: float | None = Field(default=None, ge=0, le=100)

    @field_validator("type")
    @classmethod
    def _type(cls, value: str | None) -> str | None:
        if value is not None and value not in COMPONENT_TYPES:
            raise ValueError(f"Unsupported component type. Allowed: {', '.join(COMPONENT_TYPES)}")
        return value

    @field_validator("status")
    @classmethod
    def _status(cls, value: str | None) -> str | None:
        if value is not None and value not in COMPONENT_STATUSES:
            raise ValueError(f"Unsupported status. Allowed: {', '.join(COMPONENT_STATUSES)}")
        return value

    @field_validator("criticality")
    @classmethod
    def _criticality(cls, value: str | None) -> str | None:
        if value is not None and value not in CRITICALITIES:
            raise ValueError(f"Unsupported criticality. Allowed: {', '.join(CRITICALITIES)}")
        return value

    @field_validator("name", "owner", "description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("tags")
    @classmethod
    def _tags(cls, value: list[str] | None) -> list[str] | None:
        return _clean_tags(value) if value is not None else None


class ComponentOut(ComponentBase):
    id: str
    workspace_id: str
    environment_id: str
    created_at: datetime
    updated_at: datetime


class DependencyBase(BaseModel):
    source_id: str
    target_id: str
    group_key: str = Field(default="default", min_length=1, max_length=80)
    policy: Policy = "ALL_REQUIRED"
    threshold: int = Field(default=1, ge=0, le=50)
    description: str = Field(default="", max_length=2000)
    importance: Criticality = "medium"
    fallback_exists: bool = False

    @field_validator("group_key")
    @classmethod
    def _group(cls, value: str) -> str:
        value = value.strip().lower().replace(" ", "-")
        if not value:
            raise ValueError("group_key cannot be empty")
        return value

    @field_validator("description")
    @classmethod
    def _desc(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _policy(self):
        if self.source_id == self.target_id:
            raise ValueError("A component cannot depend on itself.")
        if not self.source_id or not self.target_id:
            raise ValueError("source_id and target_id are required.")
        if self.policy == "CUSTOM_THRESHOLD" and self.threshold < 1:
            raise ValueError("CUSTOM_THRESHOLD requires a threshold of at least 1.")
        if self.policy in ("ALL_REQUIRED", "ANY_REQUIRED", "OPTIONAL") and self.threshold != 1:
            raise ValueError("threshold is only meaningful for CUSTOM_THRESHOLD.")
        return self


class DependencyCreate(DependencyBase):
    pass


class DependencyUpdate(BaseModel):
    group_key: str | None = Field(default=None, min_length=1, max_length=80)
    policy: Policy | None = None
    threshold: int | None = Field(default=None, ge=0, le=50)
    description: str | None = Field(default=None, max_length=2000)
    importance: Criticality | None = None
    fallback_exists: bool | None = None

    @field_validator("group_key")
    @classmethod
    def _group(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower().replace(" ", "-")
        if not value:
            raise ValueError("group_key cannot be empty")
        return value


class DependencyOut(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_name: str
    target_id: str
    target_name: str
    group_key: str
    policy: str
    threshold: int
    description: str
    importance: str
    fallback_exists: bool
    created_at: datetime
    updated_at: datetime


class InitialState(BaseModel):
    component_id: str
    state: Literal["available", "degraded", "unavailable"] = "unavailable"
    reason: str | None = Field(default=None, max_length=500)


class ScenarioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    environment_id: str
    initial_states: list[InitialState] = Field(min_length=1, max_length=80)

    @field_validator("name", "description")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _unique(self):
        ids = [s.component_id for s in self.initial_states]
        if len(ids) != len(set(ids)):
            raise ValueError("Each component may appear only once in a scenario.")
        return self


class ScenarioUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    initial_states: list[InitialState] | None = Field(default=None, min_length=1, max_length=80)


class ScenarioOut(BaseModel):
    id: str
    name: str
    description: str
    environment_id: str | None
    environment_name: str | None = None
    initial_states: list[dict[str, Any]]
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    last_run: dict[str, Any] | None = None
    resolved_components: list[dict[str, Any]] = []


class SimulationRequest(BaseModel):
    environment_id: str
    initial_states: list[InitialState] = Field(min_length=1, max_length=80)
    name: str = Field(default="Ad-hoc simulation", min_length=1, max_length=160)
    persist: bool = True

    @model_validator(mode="after")
    def _unique(self):
        ids = [s.component_id for s in self.initial_states]
        if len(ids) != len(set(ids)):
            raise ValueError("Each component may appear only once in a simulation.")
        return self


class ReportCreate(BaseModel):
    simulation_id: str
    title: str | None = Field(default=None, max_length=200)
    include_resilience: bool = True


class AiExplainRequest(BaseModel):
    simulation_id: str
    audience: Literal["engineering", "executive"] = "engineering"


class AiProposalRequest(BaseModel):
    description: str = Field(min_length=20, max_length=4000)


class CompareRequest(BaseModel):
    simulation_ids: list[str] = Field(min_length=2, max_length=6)


class CounterfactualChange(BaseModel):
    """A single proposed change to the infrastructure graph, applied to a
    temporary copy only."""

    kind: Literal[
        "add_component",
        "add_dependency",
        "update_dependency_policy",
        "remove_dependency",
        "set_component_status",
    ]
    component_id: str | None = None
    name: str | None = None
    type: str | None = None
    status: str | None = None
    criticality: str | None = None
    owner: str | None = None
    environment_id: str | None = None
    source_id: str | None = None
    target_id: str | None = None
    group_key: str | None = None
    policy: str | None = None
    threshold: int | None = None
    dependency_id: str | None = None


class CounterfactualPlanCreate(BaseModel):
    baseline_run_id: str
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    changes: list[CounterfactualChange] = Field(default_factory=list)
    initial_states: list[InitialState] = Field(default_factory=list, max_length=80)


class CounterfactualPlanOut(BaseModel):
    id: str
    workspace_id: str
    baseline_run_id: str | None
    name: str
    description: str
    changes: list[dict]
    baseline_result: dict
    proposed_result: dict
    comparison: dict
    graph_version: str
    created_at: datetime


def _enum_guard() -> None:  # pragma: no cover - documentation helper
    assert set(DEPENDENCY_POLICIES) == {
        "ALL_REQUIRED",
        "ANY_REQUIRED",
        "OPTIONAL",
        "CUSTOM_THRESHOLD",
    }
