"""Optional AI assistance.

The AI layer never computes impact, never mutates simulation output and never
writes to the infrastructure model. It receives structured engine evidence and
returns prose or a *proposal* that the user must explicitly confirm.
"""
from __future__ import annotations

import json
import re

import httpx

from .config import get_settings
from .models import COMPONENT_TYPES, CRITICALITIES, DEPENDENCY_POLICIES

settings = get_settings()


class AiUnavailable(RuntimeError):
    pass


class AiResponseError(RuntimeError):
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise AiResponseError("The AI response did not contain a JSON object.")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AiResponseError(f"The AI response was not valid JSON: {exc.msg}.") from exc
    if not isinstance(parsed, dict):
        raise AiResponseError("The AI response must be a JSON object.")
    return parsed


def chat_json(system: str, user: str) -> dict:
    if not settings.ai_enabled:
        raise AiUnavailable("AI assistance is not configured. Set AFTERMATH_AI_API_KEY to enable it.")
    payload = {
        "model": settings.ai_model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    headers = {"Authorization": f"Bearer {settings.ai_api_key}", "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=settings.ai_timeout) as client:
            response = client.post(
                f"{settings.ai_base_url}/chat/completions", json=payload, headers=headers
            )
        response.raise_for_status()
        body = response.json()
        content = body["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as exc:
        raise AiResponseError(
            f"The AI provider rejected the request (HTTP {exc.response.status_code})."
        ) from exc
    except (httpx.HTTPError, KeyError, IndexError, TypeError) as exc:
        raise AiResponseError("The AI provider could not be reached or returned an unexpected payload.") from exc
    return _extract_json(content)


EXPLAIN_SYSTEM = """You are an infrastructure reliability analyst inside AFTERMATH.
You explain the output of a deterministic failure-propagation engine.
Rules:
- Only use the supplied evidence. Never invent components, dependencies, numbers or causes.
- Do not change or reinterpret the impact classification.
- Say explicitly when the model is incomplete (unknown statuses, missing assumptions).
- Recommendations must name the components they refer to.
- Return strict JSON: {"summary": string, "key_points": [string], "uncertainties": [string], "recommendations": [string]}
- 2-4 key points, 1-3 uncertainties, 1-3 recommendations. No markdown."""


def explain_evidence(result: dict, findings: list[dict], audience: str) -> dict:
    evidence = {
        "audience": audience,
        "scenario": result.get("scenario_name"),
        "environment": result.get("environment"),
        "impact": result.get("impact"),
        "counts": result.get("counts"),
        "initial_conditions": [
            {"component": i["component_name"], "state": i["to_state"]}
            for i in result.get("initial_conditions", [])
        ],
        "affected_components": [
            {"name": c["name"], "state": c["state"], "criticality": c["criticality"]}
            for c in result.get("affected_components", [])
        ],
        "operations": [
            {"name": o["name"], "state": o["state"], "criticality": o["criticality"]}
            for o in result.get("operations", [])
        ],
        "paths": [
            {"component": p["component_name"], "path": p["path_names"]}
            for p in result.get("propagation_paths", [])[:12]
        ],
        "preserved_alternatives": [
            {"component": p["component_name"], "group": p["group_key"], "kept_available": p["available_providers"]}
            for p in result.get("preserved_alternatives", [])
        ],
        "assumptions": result.get("assumptions", []),
        "resilience_findings": [
            {"title": f["title"], "severity": f["severity"], "kind": f["kind"]}
            for f in findings[:12]
        ],
        "graph_version": result.get("graph_version"),
    }
    response = chat_json(
        EXPLAIN_SYSTEM,
        "Explain this verified simulation evidence.\n" + json.dumps(evidence, indent=1),
    )
    def strings(key: str, limit: int) -> list[str]:
        value = response.get(key)
        if not isinstance(value, list):
            return []
        return [v.strip() for v in value if isinstance(v, str) and v.strip()][:limit]

    summary = response.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise AiResponseError("The AI response omitted a usable summary.")
    return {
        "summary": summary.strip()[:4000],
        "key_points": strings("key_points", 5),
        "uncertainties": strings("uncertainties", 4),
        "recommendations": strings("recommendations", 4),
    }


PROPOSE_SYSTEM = """You convert an infrastructure description into a proposed dependency model for AFTERMATH.
Rules:
- Propose only what the description states or directly implies.
- Never claim the proposal is applied; it is a draft for human review.
- Component types: application, api_service, database, auth_provider, network, dns, storage, cloud,
  external_provider, message_queue, monitoring, business_operation, custom.
- Criticalities: low, medium, high, critical.
- Dependency policies: ALL_REQUIRED, ANY_REQUIRED, OPTIONAL, CUSTOM_THRESHOLD.
- A dependency means source depends on target.
- Use short slug group keys (e.g. "identity", "hosting").
- Return JSON:
{"components":[{"name":str,"type":str,"criticality":str,"owner":str,"description":str}],
 "dependencies":[{"source_name":str,"target_name":str,"group_key":str,"policy":str,"threshold":int,"description":str}],
 "notes":[str]}"""


def validate_proposal(payload: dict) -> dict:
    components = []
    seen: set[str] = set()
    raw_components = payload.get("components")
    if not isinstance(raw_components, list) or not raw_components:
        raise AiResponseError("The proposal did not contain any components.")
    for item in raw_components[:60]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        if not name or len(name) > 160 or name.lower() in seen:
            continue
        ctype = str(item.get("type", "custom")).strip()
        criticality = str(item.get("criticality", "medium")).strip()
        seen.add(name.lower())
        components.append(
            {
                "name": name,
                "type": ctype if ctype in COMPONENT_TYPES else "custom",
                "criticality": criticality if criticality in CRITICALITIES else "medium",
                "owner": str(item.get("owner", ""))[:120],
                "description": str(item.get("description", ""))[:2000],
            }
        )
    dependencies = []
    names = {c["name"].lower() for c in components}
    raw_dependencies = payload.get("dependencies")
    if isinstance(raw_dependencies, list):
        for item in raw_dependencies[:160]:
            if not isinstance(item, dict):
                continue
            source = str(item.get("source_name", "")).strip()
            target = str(item.get("target_name", "")).strip()
            if source.lower() not in names or target.lower() not in names or source.lower() == target.lower():
                continue
            policy = str(item.get("policy", "ALL_REQUIRED")).strip()
            if policy not in DEPENDENCY_POLICIES:
                policy = "ALL_REQUIRED"
            threshold = item.get("threshold", 1)
            try:
                threshold = int(threshold)
            except (TypeError, ValueError):
                threshold = 1
            if policy != "CUSTOM_THRESHOLD":
                threshold = 1
            threshold = max(1, min(threshold, 50))
            dependencies.append(
                {
                    "source_name": source,
                    "target_name": target,
                    "group_key": (str(item.get("group_key", "default")).strip().lower().replace(" ", "-") or "default")[:80],
                    "policy": policy,
                    "threshold": threshold,
                    "description": str(item.get("description", ""))[:1000],
                }
            )
    notes = [str(n)[:500] for n in payload.get("notes", []) if isinstance(n, str)][:6] if isinstance(payload.get("notes"), list) else []
    return {"components": components, "dependencies": dependencies, "notes": notes}
