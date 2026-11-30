
from ..composers.ephemeral_packet import create_ephemeral_packet
from ..analytics.roi_tracker import calculate_ephemeral_roi

def execute_ephemeral_task(goal: str, files: list[dict[str, str]], constraints: list[str], schema: str) -> dict[str, Any]:
    """
    Orchestrates a sub-task using a Dynamic Ephemeral Micro-Prompt.
    
    1. Creates a compact packet.
    2. Executes local offload (simulated for this architectural pattern).
    3. Calculates ROI.
    """
    packet = create_ephemeral_packet(goal, files, constraints, schema)
    
    # In a real implementation, this calls the local LLM via the harness
    # For now, we return the packet and simulate the ROI
    mock_result = {"status": "success", "data": "simulated_output"}
    
    # ROI Calculation
    # We estimate original context was roughly 2000 tokens
    roi = calculate_ephemeral_roi(2000, packet)
    
    return {
        "result": mock_result,
        "roi": roi,
        "packet": packet
    }
