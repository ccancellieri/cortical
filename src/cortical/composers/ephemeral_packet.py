import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict
from ..analytics.roi_tracker import calculate_ephemeral_roi

@dataclass
class EphemeralPacket:
    """
    A self-contained, isolated context packet for sub-task delegation.
    """
    atomic_goal: str
    context_extracts: List[Dict[str, str]]
    constraints: List[str]
    output_schema: str
    max_summary_tokens: int = 256

    def to_json(self) -> str:
        """Serializes the packet into a compact JSON string."""
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EphemeralPacket":
        """Creates a packet from a dictionary."""
        return cls(**data)

def create_ephemeral_packet(
    goal: str,
    files: List[Dict[str, str]],
    constraints: List[str],
    schema: str,
    max_tokens: int = 256
) -> str:
    """
    Helper to build a micro-prompt packet.
    
    :param goal: The atomic task description.
    :param files: List of {path: content} dicts (ideally pre-truncated).
    :param constraints: Technical constraints (e.g. "No commentary", "Return only JSON").
    :param schema: The expected output schema.
    :param max_tokens: Max length for the result.
    """
    packet = EphemeralPacket(
        atomic_goal=goal,
        context_extracts=files,
        constraints=constraints,
        output_schema=schema,
        max_summary_tokens=max_tokens
    )
    return packet.to_json()

def execute_ephemeral_offload(packet_json: str) -> str:
    """
    Mock execution of a local worker for the sake of this exercise.
    In production, this calls the local-offload harness.
    """
    # Simulation of a worker reading the packet and returning a JSON patch
    return json.loads(packet_json)
