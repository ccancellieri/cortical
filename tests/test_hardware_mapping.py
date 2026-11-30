import unittest
from src.cortical.hardware.models import evaluate_unsloth_fit

class TestHardwareMapping(unittest.TestCase):
    def test_low_ram_scenario(self):
        hardware = {
            "total_ram_gb": 4,
            "has_gpu": False,
            "arch": "x86_64"
        }
        result = evaluate_unsloth_fit(hardware)
        self.assertEqual(result["quantization_profile"], "UD-IQ2_XXS")
        self.assertEqual(result["max_context"], 1024)
        self.assertLess(result["confidence_score"], 0.5)

    def test_high_vram_scenario(self):
        hardware = {
            "total_ram_gb": 32,
            "has_gpu": True,
            "arch": "x86_64"
        }
        result = evaluate_unsloth_fit(hardware)
        self.assertEqual(result["quantization_profile"], "UD-Q4_K_M")
        self.assertEqual(result["max_context"], 8192)
        self.assertEqual(result["confidence_score"], 0.9)

    def test_unified_memory_scenario(self):
        hardware = {
            "total_ram_gb": 16,
            "has_gpu": True,
            "arch": "Apple_Silicon_or_ARM"
        }
        result = evaluate_unsloth_fit(hardware)
        self.assertEqual(result["quantization_profile"], "UD-Q3_K_XL")
        self.assertEqual(result["max_context"], 3072)
        self.assertEqual(result["confidence_score"], 0.9)

if __name__ == "__main__":
    unittest.main()
