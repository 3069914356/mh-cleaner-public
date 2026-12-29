from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mh_growth_assistant.advisor_chat import SYSTEM_PROMPT
from mh_growth_assistant.ai_analysis import SYSTEM_RULES
from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.batch_import import (
    _extract_price_observations,
    _parse_character,
    _parse_equipment,
    _parse_pet_equipment,
    _parse_pets,
    _semantic_lines,
)
from mh_growth_assistant.repository import GrowthRepository
from mh_growth_assistant.panorama import (
    format_equipment_numeric,
    format_pet_equipment_numeric,
    format_pet_numeric,
)


class NumericExtractionTests(unittest.TestCase):
    def test_character_equipment_pet_and_pet_equipment_numbers(self) -> None:
        character = _parse_character(
            "\n等级：109\n气血：5100\n魔法：2300\n伤害：1450\n法伤：820\n"
            "防御：980\n法防：760\n速度：420\n力量：620\n魔力：120\n体质：180\n"
            "耐力：160\n敏捷：210\n强身：83\n"
        )
        self.assertEqual(760, character["spell_defense"])
        self.assertIn('"强身": 83', character["skill_levels_json"])

        equipment_lines = _semantic_lines(
            "### 装备\n"
            "| 部位 | 等级 | 属性 | 符石/宝石 | 特技/套装 |\n"
            "|---|---:|---|---|---|\n"
            "| 武器 | 100飘带 | 命100·伤357·体29·敏-2·不磨 | 行云流水(绿黄红紫)·四孔 | 晶清诀 |\n"
            "| 项链 | 80 | 灵154·法伤9 | 4级舍利子 | — |\n"
        )
        equipment = _parse_equipment(equipment_lines)
        weapon = equipment[0]
        self.assertEqual(100, weapon["hit"])
        self.assertEqual(357, weapon["damage_stat"])
        self.assertEqual(29, weapon["constitution_stat"])
        self.assertEqual(-2, weapon["agility_stat"])
        self.assertEqual(4, weapon["rune_socket_count"])
        self.assertIn("行云流水", weapon["rune_combination"])
        self.assertIn("伤害357", format_equipment_numeric(weapon))
        necklace = equipment[1]
        self.assertEqual(154, necklace["spirit_stat"])
        self.assertEqual(9, necklace["spell_damage_stat"])
        self.assertEqual("舍利子", necklace["gem_type"])
        self.assertEqual(4, necklace["gem_level"])

        pet_lines = _semantic_lines(
            "### 宝宝\n"
            "| 名称 | 等级 | 类型 | 成长 | 资质 | 属性 | 技能 |\n"
            "|---|---:|---|---:|---|---|---|\n"
            "| 吸血鬼 | 120 | 攻宠 | 1.25 | 攻击资质1550·防御资质1300·速度资质1250 | 攻1556·速420 | 偷袭·连击·必杀·高反震 |\n"
        )
        pet = _parse_pets(pet_lines)[0]
        self.assertEqual(1.25, pet["growth"])
        self.assertEqual(1550, pet["attack_qualification"])
        self.assertEqual(1300, pet["defense_qualification"])
        self.assertEqual(1250, pet["speed_qualification"])
        self.assertEqual(1556, pet["attack_stat"])
        self.assertEqual(420, pet["speed_stat"])
        self.assertEqual(4, pet["skill_count"])
        self.assertIn("高反震", pet["skill_names"])
        self.assertIn("攻资1550", format_pet_numeric(pet))

        pet_equipment = _parse_pet_equipment(
            _semantic_lines(
                "### 宠物装备\n"
                "宠物装备类型：项圈\n装备名称：疾风项圈\n等级：85\n"
                "属性：伤害32·气血85·速度18\n技能：连击套\n"
            )
        )[0]
        self.assertEqual(32, pet_equipment["damage_stat"])
        self.assertEqual(85, pet_equipment["hp_stat"])
        self.assertEqual(18, pet_equipment["speed_stat"])
        self.assertIn("速度18", format_pet_equipment_numeric(pet_equipment))
        self.assertEqual("数字属性未记录", format_pet_numeric({"pet_name": "资料不足"}))

    def test_prices_include_level_range_and_cny_preview(self) -> None:
        observations = _extract_price_observations(
            "物价表_20260809.md",
            "# 套装装备\n| 物品 | 等级 | 属性 | 价格 |\n"
            "|---|---:|---|---:|\n| 速度鞋 | 120 | 速度55 | 3000W |\n"
            "| 攻宠 | 119 | 成长1.25 | 3200-4000W |\n",
        )
        self.assertEqual(2, len(observations))
        self.assertEqual(120, observations[0]["item_level"])
        self.assertEqual(3000, observations[0]["game_coin_wan"])
        self.assertEqual(210, observations[0]["cny_equivalent"])
        self.assertEqual(3200, observations[1]["game_coin_min_wan"])
        self.assertEqual(4000, observations[1]["game_coin_max_wan"])
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = AnalysisRepository(Path(temp_dir) / "analysis.sqlite3")
            record_ids = repository.add_historical_price_records(
                [observations[0]], server_name="威海卫"
            )
            saved = repository.get_price_record(record_ids[0])
            self.assertEqual(120, saved["item_level"])
            self.assertEqual(3000, saved["game_coin_amount_wan"])
            self.assertAlmostEqual(210, saved["cny_equivalent"], places=6)

    def test_new_numeric_fields_round_trip_without_overwriting_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = GrowthRepository(Path(temp_dir) / "account.sqlite3")
            group_id = repository.create_group({"group_name": "数字测试", "server_name": "威海卫"})
            account_id = repository.upsert_account(
                group_id, 1, {"character_name": "数字号", "sect": "天宫"}
            )
            first = repository.save_sections_snapshot(
                account_id,
                {
                    "character": {"level": 109, "damage": 1500, "skill_levels_json": '{"强身":83}'},
                    "equipment": [{
                        "slot": "武器", "item_level": 100, "primary_stats": "伤407·体29",
                        "damage_stat": 407, "constitution_stat": 29, "rune_socket_count": 4,
                    }],
                    "pets": [{
                        "pet_name": "吸血鬼", "growth": 1.25, "attack_qualification": 1550,
                        "skill_count": 4, "skill_names": "偷袭、连击、必杀、高反震",
                    }],
                    "pet_equipment": [{
                        "equipment_type": "项圈", "damage_stat": 32, "speed_stat": 18,
                    }],
                },
            )
            second = repository.save_sections_snapshot(
                account_id, {"character": {"level": 109, "damage": 1520}}
            )
            old = repository.get_snapshot(account_id, first["snapshot_id"])
            latest = repository.get_snapshot(account_id, second["snapshot_id"])
            self.assertEqual(407, old["equipment"][0]["damage_stat"])
            self.assertEqual(407, latest["equipment"][0]["damage_stat"])
            self.assertEqual(1500, old["character"]["damage"])
            self.assertEqual(1520, latest["character"]["damage"])

    def test_ai_rules_require_numeric_first_and_no_guessing(self) -> None:
        for rules in (SYSTEM_PROMPT, SYSTEM_RULES):
            self.assertIn("结构化数字", rules)
            self.assertIn("差值", rules)
            self.assertIn("未记录", rules)
            self.assertIn("禁止", rules)


if __name__ == "__main__":
    unittest.main()
