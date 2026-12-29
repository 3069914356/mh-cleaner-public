from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from mh_growth_assistant.analysis_repository import AnalysisRepository
from mh_growth_assistant.personal_market import (
    PersonalMarketService,
    classify_market_message,
    format_market_decision,
)


class PersonalMarketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repository = AnalysisRepository(Path(self.temp.name) / "analysis.sqlite3")
        self.service = PersonalMarketService(self.repository)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def save(self, text: str, *, days_ago: int = 0):
        prepared = self.service.prepare(text, default_server="威海卫")
        prepared["draft"]["observed_at"] = (
            date.today() - timedelta(days=days_ago)
        ).isoformat()
        return self.service.confirm_and_analyze(prepared, allow_duplicate=True)

    def test_natural_game_coin_amounts_and_item_kinds(self) -> None:
        cases = (
            ("70级装备9.5万", "EQUIPMENT", 9.5),
            ("70级武器10.5万", "EQUIPMENT", 10.5),
            ("威海卫摊位看到70级武器，伤害300，价格105000游戏币", "EQUIPMENT", 10.5),
            ("这个紫色七情符石8万", "RUNE", 8.0),
            ("3级舍利子12万", "GEM", 12.0),
            ("金甲仙衣65万", "MAGIC_ITEM", 65.0),
        )
        for text, kind, price in cases:
            with self.subTest(text=text):
                prepared = self.service.prepare(text)
                self.assertEqual(kind, prepared["draft"]["item_kind"])
                self.assertAlmostEqual(price, prepared["draft"]["game_coin_price_wan"])

    def test_stall_and_transactions_are_separate_trust_levels(self) -> None:
        stall = self.service.prepare("威海卫摊位看到70级武器10.5万")
        purchase = self.service.prepare("我10万买下了70级武器")
        sale = self.service.prepare("我12万卖掉了70级武器")
        self.assertEqual(("STALL_OBSERVATION", "ASKING_PRICE", "B"), (
            stall["draft"]["source_type"], stall["draft"]["price_type"], stall["draft"]["credibility_grade"],
        ))
        self.assertEqual(("USER_PURCHASE", "TRANSACTION_PRICE", "A"), (
            purchase["draft"]["source_type"], purchase["draft"]["price_type"], purchase["draft"]["credibility_grade"],
        ))
        self.assertEqual("USER_SALE", sale["draft"]["source_type"])

    def test_one_sample_refuses_bargain_overclaim(self) -> None:
        self.save("威海卫摊位看到70级武器10万", days_ago=1)
        current = self.save("威海卫摊位看到70级武器5万")
        self.assertEqual("INSUFFICIENT_DATA", current["judgement"])
        self.assertEqual("低", current["confidence"])
        self.assertIn("不能判断", format_market_decision(current))

    def test_time_weighted_median_and_bargain_grades(self) -> None:
        for index, price in enumerate((9.5, 10, 10.5, 11, 11.5)):
            self.save(f"威海卫摊位看到70级武器，伤害300，价格{price}万", days_ago=index + 1)
        a_grade = self.save("威海卫摊位看到70级武器，伤害300，价格8万")
        s_grade = self.save("威海卫摊位看到70级武器，伤害300，价格5万")
        self.assertEqual("A", a_grade["judgement"])
        self.assertEqual("S", s_grade["judgement"])
        self.assertTrue(a_grade["second_price_check"])
        self.assertGreaterEqual(a_grade["sample_count"], 5)

    def test_different_equipment_and_pet_features_are_not_exact_matches(self) -> None:
        old = self.save("威海卫摊位看到70级武器，伤害300，命中400，价格10万")
        equipment = self.save("威海卫摊位看到70级武器，伤害100，命中100，价格5万")
        self.assertNotEqual("EXACT_FEATURE", equipment["similarity_tier"])
        pet_old = self.save("威海卫摊位看到120级吸血鬼，攻资1556，成长1.25，5技能，价格50万")
        pet = self.save("威海卫摊位看到120级吸血鬼，攻资1200，成长1.10，2技能，价格20万")
        self.assertNotEqual("EXACT_FEATURE", pet["similarity_tier"])
        self.assertNotEqual(old["market_sample_id"], pet_old["market_sample_id"])

    def test_duplicate_requires_explicit_choice(self) -> None:
        self.save("威海卫摊位看到70级武器10万")
        duplicate = self.service.prepare("威海卫摊位看到70级武器10万")
        self.assertIsNotNone(duplicate["possible_duplicate"])
        with self.assertRaisesRegex(ValueError, "重复观察"):
            self.service.confirm_and_analyze(duplicate)
        saved = self.service.confirm_and_analyze(duplicate, allow_duplicate=True)
        self.assertGreater(saved["market_sample_id"], 1)

    def test_correction_is_append_only(self) -> None:
        first = self.save("威海卫摊位看到70级武器8万")
        corrected = self.service.correct(
            first["market_sample_id"], "刚才那个价格不是8万，是8.8万"
        )
        original = self.service.get_sample(first["market_sample_id"])
        revision = self.service.get_sample(corrected["correction_sample_id"])
        self.assertEqual(8.0, original["game_coin_price_wan"])
        self.assertEqual(8.8, revision["game_coin_price_wan"])
        self.assertEqual(first["market_sample_id"], revision["corrects_sample_id"])
        self.assertEqual(original["market_item_fingerprint"], revision["market_item_fingerprint"])

    def test_real_purchase_sale_profit_cycle(self) -> None:
        purchase = self.save("我8万买下了70级武器，伤害300")
        sale = self.save("我10.5万卖掉了70级武器，伤害300")
        summary = self.service.performance_summary()
        self.assertEqual(1, summary["actual_purchases"])
        self.assertEqual(1, summary["successful_resales"])
        self.assertAlmostEqual(2.5, summary["cumulative_profit_wan"])
        self.assertNotEqual(purchase["market_sample_id"], sale["market_sample_id"])

    def test_route_separates_fact_updates_from_market_observations(self) -> None:
        self.assertEqual("MARKET_OBSERVATION", classify_market_message("70级武器10.5万")["route"])
        self.assertEqual(
            "ADVISOR",
            classify_market_message("120鞋子，速度55，价格3000万，适合谁？")["route"],
        )
        self.assertEqual(
            "MARKET_OBSERVATION",
            classify_market_message("摊位看到一个120鞋子，速度55，3000万，记录一下")["route"],
        )
        self.assertEqual("ADVISOR", classify_market_message("龙V攻修已经8了")["route"])
        self.assertEqual("ADVISOR", classify_market_message("刚才说错了，龙V项链不是灵104，是灵90")["route"])
        self.assertEqual("MARKET_OBSERVATION", classify_market_message("刚才那个价格不是8万，是8.8万")["route"])


if __name__ == "__main__":
    unittest.main()
