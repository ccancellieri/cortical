import unittest
import json
from src.cortical.composers.ephemeral_packet import create_ephemeral_packet
from src.cortical.analytics.roi_tracker import calculate_ephemeral_roi

class TestEphemeralOrchestration(unittest.TestCase):
    def test_packet_generation(self):
        goal = "Summarize the file content"
        files = [{"path": "test.txt", "content": "This is a test file."}]
        constraints = ["Use max 10 words."]
        schema = '{"type": "object", "properties": {"summary": {"type": "string"}}}'
        
        packet = create_ephemeral_packet(goal, files, constraints, schema)
        data = json.loads(packet)
        
        self.assertEqual(data["atomic_goal"], goal)
        self.assertEqual(len(data["context_extracts"]), 1)
        self.assertEqual(data["max_summary_tokens"], 256)

    def test_roi_calculation(self):
        # Mock a scenario: Original context was 1000 tokens.
        # Ephemeral packet is small.
        packet = create_ephemeral_packet(
            "task", 
            [{"path": "a", "content": "b"}], 
            ["c"], 
            "{\"d\": \"e\"}"
        )
        
        # Original context (approximate)
        original_tokens = 1000
        
        roi = calculate_ephemeral_roi(original_tokens, packet)
        
        self.assertGreater(roi["tokens_saved"], 0)
        self.assertGreater(roi["roi_percentage"], 50)

if __name__ == "__main__":
    unittest.main()
