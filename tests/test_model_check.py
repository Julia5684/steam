import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workers


class ModelCheckTests(unittest.TestCase):
    def check(self, adapter, entries, levels, catalog):
        agent = {"adapter": adapter, "models": entries}
        with patch.object(workers, "_command", return_value=[adapter]), \
             patch.object(workers, "_login"), \
             patch.object(workers, "_probe", side_effect=[("v1", ""), (catalog, "")]):
            return workers.check_worker(adapter, agent, levels, Path.cwd())

    def test_codex_reports_live_levels_and_default_beyond_allowed_subset(self):
        catalog = json.dumps({"models": [
            {"slug": "sol", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "max"}],
             "default_reasoning_level": "low"},
            {"slug": "astra", "supported_reasoning_levels": [{"effort": "high"}]}
        ]})
        result = self.check("codex", {"sol": {"levels": ["max"], "default": "max"}, "astra": ["high"]},
                            {"sol": ["max"], "astra": ["high"]}, catalog)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["models"], {"sol": ["max"], "astra": ["high"]})
        self.assertEqual(result["model_catalog"]["sol"], {"levels": ["low", "max"], "default": "low",
                                                          "default_source": "cli"})
        self.assertIsNone(result["model_catalog"]["astra"]["default"])

    def test_agy_resolves_picker_entries_and_labels_config_default(self):
        catalog = "\n".join([
            "gemini-4-neon-low\tGemini 4 Neon (Low)",
            "gemini-4-neon-xhigh\tGemini 4 Neon (XHigh)",
            "gemini-pro-orchestrator-neon\tOrchestrator (Neon)",
            "gemini-pro-orchestrator\tOrchestrator (Carbon)",
        ])
        entries = {
            "gemini-4-neon": {"levels": ["low", "high"], "default": "low"},
            "gemini-pro-orchestrator": {"levels": ["default"], "default": "default"},
            "gemini-pro-orchestrator-neon": ["default"],
            "gemini-4-carbon": {"levels": ["medium"], "default": "medium"},
        }
        allowed = {name: value["levels"] if isinstance(value, dict) else value for name, value in entries.items()}
        result = self.check("antigravity", entries, allowed, catalog)
        self.assertEqual(result["status"], "attention")
        self.assertEqual(result["missing_models"], {"gemini-4-neon": ["high"], "gemini-4-carbon": ["medium"]})
        self.assertEqual(result["models"]["gemini-4-neon"], ["low"])
        models = result["model_catalog"]
        self.assertEqual(models["gemini-4-neon"], {"levels": ["low", "xhigh"], "default": "low",
                                                  "default_source": "config"})
        self.assertEqual(models["gemini-pro-orchestrator"], {"levels": ["default"], "default": "default",
                                                            "default_source": "config"})
        self.assertIsNone(models["gemini-pro-orchestrator-neon"]["default"])
        self.assertEqual(models["gemini-4-carbon"], {"levels": [], "default": None, "default_source": None})


if __name__ == "__main__":
    unittest.main()
