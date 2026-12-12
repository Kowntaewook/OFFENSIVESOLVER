"""Structured output types for solver agents."""

from pydantic import BaseModel, Field


class FlagFound(BaseModel):
    flag: str
    method: str = Field(
        description=(
            "After CTFd confirms the flag, write a detailed Markdown solution: root cause, chronological "
            "analysis, exact reproducible PoC and payloads, how the flag was derived, and the observed "
            "validation result. Use only verified evidence; clearly state when a step or standalone PoC "
            "could not be confirmed."
        ),
    )


def solver_output_json_schema() -> dict:
    """JSON schema for solver structured output — shared by Claude SDK and Codex.

    Only flag_found is allowed — solvers must keep working until they find a flag.
    No gave_up option forces persistent solving behavior.
    """
    return {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": ["flag_found"]},
            "flag": {"type": "string"},
            "method": {
                "type": "string",
                "description": (
                    "After CTFd confirms the flag, write a detailed Markdown solution: root cause, "
                    "chronological analysis, exact reproducible PoC and payloads, how the flag was "
                    "derived, and the observed validation result. Use only verified evidence; state "
                    "clearly when a step or standalone PoC could not be confirmed."
                ),
            },
        },
        "required": ["type", "flag", "method"],
        "additionalProperties": False,
    }
