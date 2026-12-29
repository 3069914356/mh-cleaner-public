from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.equipment_effects import EquipmentEffectCalculator
from mh_growth_assistant.formula_database import FormulaRepository, connect_formula_database
from mh_growth_assistant.knowledge_repository import KnowledgeRepository


class EquipmentEffectCalculatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.knowledge_path = root / "knowledge.sqlite3"
        KnowledgeRepository(self.knowledge_path)
        self.formulas = FormulaRepository(root / "formulas.sqlite3", self.knowledge_path)
        self.formulas.seed_verified_equipment_formulas()
        self.calculator = EquipmentEffectCalculator(self.formulas)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_moon_stone_example_is_115_plus_60_equals_175(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "衣服", "item_name": "70级衣服", "item_level": 70,
            "defense_stat": 115, "gem_type": "月亮石", "gem_level": 5,
        })
        self.assertEqual(115, result["base_contributions"]["defense"])
        self.assertEqual(60, result["enhancement_contributions"]["defense"])
        self.assertEqual(175, result["total_contributions"]["defense"])
        self.assertIn("12×5=60", result["formula_calculations"][0]["calculation"])

    def test_imported_finished_value_is_not_counted_twice(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "鞋子", "speed_stat": 40, "gem_type": "黑宝石", "gem_level": 5,
            "primary_stats": "敏捷+31、防御+27、速度+40；镶嵌黑宝石5级",
        })
        self.assertEqual(0, result["base_contributions"]["speed"])
        self.assertEqual(40, result["enhancement_contributions"]["speed"])
        self.assertEqual(40, result["total_contributions"]["speed"])
        self.assertEqual("FINAL_DISPLAY", result["recorded_value_basis"])

    def test_free_text_base_value_can_be_calculated(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "衣服", "primary_stats": "基础防御115",
            "gem_summary": "5级月亮石",
        })
        self.assertEqual(115, result["base_contributions"]["defense"])
        self.assertEqual(175, result["total_contributions"]["defense"])

    def test_remove_equipment_subtracts_contribution_from_observed_panel(self) -> None:
        equipment = [{
            "slot": "衣服", "defense_stat": 115,
            "gem_type": "月亮石", "gem_level": 5,
        }]
        result = self.calculator.project_remove_slot(
            {"defense": 800, "hp": 3000}, equipment, "衣服"
        )
        self.assertEqual(-175, result["deltas"]["defense"])
        self.assertEqual(625, result["projected_panel"]["defense"])
        self.assertEqual(3000, result["projected_panel"]["hp"])

    def test_confirmed_projection_returns_full_character_and_audit(self) -> None:
        character = {"level": 109, "defense": 800, "hp": 3000}
        old = [{
            "slot": "衣服", "defense_stat": 115,
            "gem_type": "月亮石", "gem_level": 5,
        }]
        result = self.calculator.apply_panel_projection(character, old, [])
        self.assertEqual(625, result["character"]["defense"])
        self.assertEqual(109, result["character"]["level"])
        self.assertEqual("EQUIPMENT_FORMULA", result["field_changes"][0]["source"])

    def test_current_loadout_is_not_added_twice(self) -> None:
        equipment = [{"slot": "腰带", "hp_stat": 80, "gem_summary": "5锻光芒石"}]
        result = self.calculator.project_panel({"hp": 4200}, equipment, equipment)
        self.assertEqual({}, result["deltas"])
        self.assertEqual(4200, result["projected_panel"]["hp"])

    def test_weapon_hit_converts_to_panel_damage_for_remove_projection(self) -> None:
        weapon = {"slot": "武器", "damage_stat": 380, "hit": 450}
        item = self.calculator.calculate_item(weapon)
        self.assertEqual(530, item["weapon_total_damage"])
        self.assertEqual(530, item["panel_contributions"]["damage"])
        result = self.calculator.project_remove_slot({"damage": 1500}, [weapon], "武器")
        self.assertEqual(970, result["projected_panel"]["damage"])

    def test_conditional_effect_does_not_change_static_panel(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "鞋子", "speed_stat": 30, "special_effects": "晶清诀",
        })
        self.assertEqual(30, result["total_contributions"]["speed"])
        self.assertEqual(["晶清诀"], result["conditional_effects"])
        self.assertTrue(any("不加入常驻面板" in item for item in result["warnings"]))

    def test_extended_gems_and_multiple_gems_are_calculated(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "衣服", "defense_stat": 100,
            "gem_details": [
                {"gem_type": "翡翠石", "gem_level": 3},
                {"gem_type": "光芒石", "gem_level": 2},
            ],
        })
        self.assertEqual(36, result["enhancement_contributions"]["spell_defense"])
        self.assertEqual(80, result["enhancement_contributions"]["hp"])
        self.assertEqual(100, result["total_contributions"]["defense"])

    def test_star_stone_calculates_each_explicit_base_line(self) -> None:
        result = self.calculator.calculate_item({
            "slot": "佩饰", "star_stone_level": 5,
            "star_stone_base_attributes": {"hp": 60, "defense": 12},
        })
        self.assertEqual(200, result["total_contributions"]["hp"])
        self.assertEqual(52, result["total_contributions"]["defense"])

    def test_verified_rune_combination_is_conditional_not_static(self) -> None:
        result = self.calculator.calculate_item(
            {"slot": "衣服", "rune_combination": "行云流水", "rune_socket_count": 4},
            character={"level": 109}, account={"sect": "普陀山"},
        )
        self.assertEqual({}, result["enhancement_contributions"])
        self.assertEqual(109, result["conditional_calculations"][0]["value"])
        self.assertIn("仅对NPC", result["conditional_calculations"][0]["condition"])

    def test_legacy_pending_queue_is_eliminated_without_blind_confirmation(self) -> None:
        with connect_formula_database(self.formulas.database_path) as connection:
            connection.execute(
                "UPDATE formulas SET review_status='PENDING_REVIEW', expression='' WHERE formula_name='月亮石防御提升'"
            )
        report = self.formulas.auto_review_existing()
        self.assertEqual(1, report["processed"])
        self.assertEqual(1, report["rejected"])
        self.assertEqual(0, self.formulas.count("PENDING_REVIEW"))

    def test_seeded_formula_database_has_no_pending_review_state(self) -> None:
        self.assertEqual(0, self.formulas.count("PENDING_REVIEW"))
        self.assertGreaterEqual(self.formulas.count("CONFIRMED"), 30)


if __name__ == "__main__":
    unittest.main()
