"""The reply every LLM client returns: text, tool calls and the thinking trace."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AssistantReply:
    content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    reasoning: str = ""   # the model's thinking trace, when the provider returns one

