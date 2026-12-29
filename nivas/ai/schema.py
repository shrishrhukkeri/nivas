"""The one reply shape every model must return."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SEVERITY = ("info", "advisory", "warning", "critical")


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["info", "advisory", "warning", "critical"]
    explanation: str = Field(min_length=10, max_length=600)
    likely_cause: str = Field(min_length=3, max_length=240)
    actions: list[str] = Field(max_length=4)
    emergency_summary: str = Field(max_length=400)
    confidence: float = Field(ge=0, le=1)


def reply_schema(action_ids: list[str]) -> dict:
    """JSON schema for constrained decoding. Action ids are limited to the tested list."""
    item = {"type": "string", "enum": action_ids} if action_ids else {"type": "string"}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "severity": {"type": "string", "enum": list(SEVERITY)},
            "explanation": {"type": "string", "description": "One or two short sentences for the occupant, 20 words at most."},
            "likely_cause": {"type": "string", "description": "One short phrase."},
            "actions": {"type": "array", "items": item, "description": "Up to 3 ids from the actions list, best first."},
            "emergency_summary": {"type": "string", "description": "One sentence for responders, or empty when there is no hazard."},
            "confidence": {"type": "number", "description": "0 to 1"},
        },
        "required": ["severity", "explanation", "likely_cause", "actions", "emergency_summary", "confidence"],
    }


def supervisor_schema(action_ids: list[str]) -> dict:
    s = reply_schema(action_ids)
    s["properties"]["escalate_now"] = {"type": "boolean", "description": "True only if waiting for the occupant is too dangerous."}
    s["required"] = s["required"] + ["escalate_now"]
    return s


def review_schema(action_ids: list[str]) -> dict:
    s = reply_schema(action_ids)
    s["properties"]["approved"] = {"type": "boolean", "description": "True if the draft is accurate, safe and clear."}
    s["required"] = s["required"] + ["approved"]
    return s
