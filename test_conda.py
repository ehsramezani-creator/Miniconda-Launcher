import unittest

from conda_manager import CondaManager


class CondaManagerTests(unittest.TestCase):
    def test_parses_standard_conda_environment_prefixes(self):
        manager = CondaManager(conda_executable="conda")
        manager.info = {
            "root_prefix": r"C:\\Miniconda3",
            "envs": [r"C:\\Miniconda3", r"C:\\Miniconda3\\envs\\science"],
        }
        manager.set_selected_environment("science")

        self.assertEqual(
            manager.get_environments(),
            [{"name": "base", "selected": False}, {"name": "science", "selected": True}],
        )

    def test_parses_legacy_environment_details(self):
        manager = CondaManager(conda_executable="conda")
        manager.info = {"envs_details": {"one": {"name": "base"}, "two": {"name": "ml"}}}

        self.assertEqual([item["name"] for item in manager.get_environments()], ["base", "ml"])


if __name__ == "__main__":
    unittest.main()
