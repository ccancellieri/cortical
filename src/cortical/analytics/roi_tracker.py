import json
from typing import Dict, Any

def calculate_ephemeral_roi(original_context_size: int, ephemeral_packet: str) -> Dict[str, Any]:
    """
    Calculates the token savings of using an ephemeral packet vs. the original context.
    
    :param original_context_size: Estimated tokens in the original context.
    :param ephemeral_packet: The generated JSON/TOON string.
    :return: A dictionary with ROI metrics.
    """
    # Estimate tokens in the packet (roughly 4 chars per token)
    packet_tokens = len(ephemeral_packet) // 4
    
    savings = original_context_size - packet_tokens
    roi_pct = (savings / original_context_size * 100) if original_context_size > 0 else 0
    
    return {
        "original_tokens": original_context_size,
        "ephemeral_tokens": packet_tokens,
        "tokens_saved": max(0, savings),
        "roi_percentage": round(roi_pct, 2)
    }

def log_roi_report(data: Dict[str, Any]) -> str:
    """Formats the ROI report for the ledger."""
    return f"ROI Report: Saved {data['tokens_saved']} tokens ({data['roi_percentage']}%)"
