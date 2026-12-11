import tempfile
import unittest
from pathlib import Path

from learning.skills_manager import SkillsManager


class SkillsManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manager = SkillsManager(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_selects_only_relevant_enabled_skill_for_agent(self):
        lead_skill = self.manager.create_skill(
            agent="sales",
            category="lead_generation",
            name="Генерация лидов",
            description="Поиск потенциальных клиентов.",
            instruction="Составь план поиска лидов.",
            keywords=["лид", "потенциальный клиент"],
        )
        self.manager.create_skill(
            agent="sales",
            category="pricing",
            name="Ценообразование",
            description="Обоснование цены.",
            instruction="Сравни варианты цены.",
            keywords=["цена", "стоимость"],
        )

        selected = self.manager.select_for_request("sales", "Найти лиды")
        self.assertEqual([skill["id"] for skill in selected], [lead_skill["id"]])
        self.assertEqual(self.manager.select_for_request("product_manager", "Найти лиды"), [])
        context = self.manager.build_context("sales", "Найти лиды")
        self.assertIn("Составь план поиска лидов.", context)
        self.assertNotIn("Сравни варианты цены.", context)

    def test_create_edit_toggle_and_reload_skill(self):
        created = self.manager.create_skill(
            agent="product_manager",
            category="market_research",
            name="Исследование рынка",
            description="Проверка рыночной гипотезы.",
            instruction="Составь план исследования.",
            keywords=["исследование рынка"],
        )
        updated = self.manager.update_skill(
            created["id"],
            name="Исследование сегмента",
            description="Обновлённое описание.",
            instruction="Проведи проверку гипотезы.",
            enabled=False,
        )

        self.assertFalse(updated["enabled"])
        self.assertEqual(self.manager.select_for_request(
            "product_manager",
            "исследование рынка",
        ), [])

        reloaded = SkillsManager(self.temp_dir.name).get_skill(created["id"])
        self.assertEqual(reloaded["name"], "Исследование сегмента")
        self.assertEqual(reloaded["instruction"], "Проведи проверку гипотезы.")
        self.assertFalse(reloaded["enabled"])

        enabled = self.manager.update_skill(created["id"], enabled=True)
        self.assertTrue(enabled["enabled"])
        self.assertEqual(
            len(self.manager.select_for_request(
                "product_manager",
                "исследование рынка",
            )),
            1,
        )

    def test_duplicate_skill_category_is_rejected(self):
        self.manager.create_skill(
            agent="sales",
            category="pricing",
            name="Ценообразование",
            description="Описание.",
            instruction="Инструкция.",
        )
        with self.assertRaises(ValueError):
            self.manager.create_skill(
                agent="sales",
                category="pricing",
                name="Дубликат",
                description="Описание.",
                instruction="Инструкция.",
            )

    def test_repository_travel_skills_load_and_match_requests(self):
        manager = SkillsManager()
        expected_requests = {
            "travel/travel_planning": "спланировать поездку на выходные",
            "travel/flight_hotel_research": (
                "сравнить авиабилеты и отель, учесть багаж"
            ),
            "travel/visa_entry_requirements": (
                "проверить визовые требования и транзит"
            ),
            "travel/local_transport": "как добраться из аэропорта на метро",
            "travel/travel_budget_preparation": "рассчитать бюджет поездки",
        }

        installed = manager.list_skills(agent="travel")
        self.assertEqual(
            {skill["id"] for skill in installed},
            set(expected_requests),
        )
        for expected_id, request in expected_requests.items():
            with self.subTest(skill=expected_id):
                selected = manager.select_for_request("travel", request)
                self.assertEqual(
                    [skill["id"] for skill in selected],
                    [expected_id],
                )
                instruction = selected[0]["instruction"]
                for section in (
                    "## Назначение и активация",
                    "## Порядок работы",
                    "## Проверка информации",
                    "## Формат результата",
                    "## Источники данных",
                ):
                    self.assertIn(section, instruction)
                self.assertRegex(instruction.casefold(), r"дат[ау] проверки")
                self.assertIn("брониру", instruction.casefold())

    def test_travel_skill_can_be_disabled_and_edited(self):
        source = SkillsManager().get_skill(
            "travel/flight_hotel_research"
        )
        manager = SkillsManager(self.temp_dir.name)
        skill = manager.create_skill(
            agent="travel",
            category=source["category"],
            name=source["name"],
            description=source["description"],
            instruction=source["instruction"],
            keywords=source["keywords"],
        )
        edited_instruction = "Сначала проверь включённый багаж."

        disabled = manager.update_skill(
            skill["id"],
            enabled=False,
            instruction=edited_instruction,
        )
        self.assertFalse(disabled["enabled"])
        self.assertEqual(
            manager.select_for_request(
                "travel",
                "сравнить авиабилеты и отель, учесть багаж",
            ),
            [],
        )

        reloaded = SkillsManager(self.temp_dir.name).get_skill(skill["id"])
        self.assertFalse(reloaded["enabled"])
        self.assertEqual(reloaded["instruction"], edited_instruction)
        enabled = manager.update_skill(skill["id"], enabled=True)
        self.assertEqual(
            [item["id"] for item in manager.select_for_request(
                "travel",
                "сравнить авиабилеты и отель, учесть багаж",
            )],
            [skill["id"]],
        )
        self.assertTrue(enabled["enabled"])

    def test_logistics_skills_are_registered_with_source_attribution(self):
        manager = SkillsManager()
        skills = manager.list_skills(agent="logistics")
        expected_ids = {
            "logistics/international_customs",
            "logistics/import_export",
            "logistics/incoterms",
            "logistics/carrier_comparison",
            "logistics/shipping_cost",
            "logistics/route_optimization",
            "logistics/inventory_warehouse",
            "logistics/supplier_sourcing",
            "logistics/shipment_tracking",
            "logistics/delivery_claims",
        }

        self.assertEqual({skill["id"] for skill in skills}, expected_ids)
        for skill in skills:
            with self.subTest(skill=skill["id"]):
                self.assertEqual(skill["agent"], "logistics")
                self.assertTrue(skill["enabled"])
                self.assertTrue(skill["description"])
                self.assertTrue(skill["keywords"])
                metadata = (
                    manager.skills_dir
                    / "logistics"
                    / skill["category"]
                    / "SKILL.md"
                ).read_text(encoding="utf-8")
                self.assertIn("source:", metadata)
                self.assertIn("author:", metadata)
                self.assertIn('license: "MIT"', metadata)
                self.assertIn("## Назначение и активация", skill["instruction"])
                self.assertIn("## Алгоритм работы", skill["instruction"])
                self.assertIn("## Проверка информации", skill["instruction"])
                self.assertIn("## Формат результата", skill["instruction"])
                self.assertIn("## Источники данных", skill["instruction"])
                self.assertIn("автор", skill["instruction"].casefold())
                self.assertIn("github.com", skill["instruction"])

    def test_logistics_skills_are_loaded_only_for_matching_tasks(self):
        manager = SkillsManager()
        probes = {
            "logistics/international_customs": (
                "Организовать международную отправку груза."
            ),
            "logistics/import_export": (
                "Проверить документы для импорта и экспорта груза."
            ),
            "logistics/incoterms": (
                "Сравнить условия Incoterms® DAP и FCA в контракте."
            ),
            "logistics/carrier_comparison": (
                "Сравнить перевозчиков по SLA и цене."
            ),
            "logistics/shipping_cost": (
                "Рассчитать стоимость доставки по тарифу."
            ),
            "logistics/route_optimization": (
                "Оптимизировать маршрут доставки по нескольким точкам."
            ),
            "logistics/inventory_warehouse": (
                "Рассчитать точку пополнения запасов на складе."
            ),
            "logistics/supplier_sourcing": (
                "Подготовить RFQ и найти поставщика."
            ),
            "logistics/shipment_tracking": (
                "Отследить груз по трек-номеру перевозчика."
            ),
            "logistics/delivery_claims": (
                "Подготовить претензию перевозчику по повреждению груза."
            ),
        }

        for expected_id, request in probes.items():
            with self.subTest(skill=expected_id):
                selected = manager.select_for_request("logistics", request)
                selected_ids = [skill["id"] for skill in selected]
                self.assertIn(expected_id, selected_ids)
                self.assertLessEqual(len(selected), 2)
        sales_skills = manager.select_for_request(
            "sales",
            "международная отправка",
        )
        self.assertFalse(any(
            skill["id"].startswith("logistics/")
            for skill in sales_skills
        ))

    def test_life_skills_are_registered_and_selected_on_demand(self):
        manager = SkillsManager()
        probes = {
            "life/goal_setting": "Помоги поставить цель на месяц.",
            "life/daily_planning": "Составить план на день.",
            "life/task_prioritization": "Расставить приоритеты задач.",
            "life/habit_building": "Хочу создать новую привычку.",
            "life/inbox_triage": (
                "Разбери хаотичный список дел, заметок и мыслей."
            ),
            "life/focus_friendly_support": (
                "Составь ADHD-friendly план, мне трудно начать."
            ),
        }

        installed = manager.list_skills(agent="life")
        self.assertEqual(
            {skill["id"] for skill in installed},
            set(probes),
        )
        for expected_id, request in probes.items():
            with self.subTest(skill=expected_id):
                selected = manager.select_for_request("life", request)
                self.assertEqual(
                    [skill["id"] for skill in selected],
                    [expected_id],
                )
                self.assertLessEqual(len(selected), 2)
                for section in (
                    "## Назначение и активация",
                    "## Алгоритм работы",
                    "## Проверка информации",
                    "## Формат результата",
                    "## Источники данных",
                ):
                    self.assertIn(section, selected[0]["instruction"])

        sales_skill_ids = [
            skill["id"]
            for skill in manager.select_for_request(
                "sales",
                "Помоги поставить цель на месяц.",
            )
        ]
        self.assertFalse(any(
            skill_id.startswith("life/")
            for skill_id in sales_skill_ids
        ))

    def test_life_skills_include_source_attribution_and_opt_in_focus_support(self):
        manager = SkillsManager()
        goal_skill = manager.get_skill("life/goal_setting")
        focus_skill = manager.get_skill("life/focus_friendly_support")

        self.assertIn("WHOISABHISHEKADHIKARI", goal_skill["instruction"])
        self.assertIn("CC BY 4.0", goal_skill["instruction"])
        self.assertIn("Ayoub Ghriss", focus_skill["instruction"])
        self.assertIn("MIT", focus_skill["instruction"])
        self.assertNotIn(
            "life/focus_friendly_support",
            [
                skill["id"]
                for skill in manager.select_for_request(
                    "life",
                    "Помоги мне спланировать день.",
                )
            ],
        )

    def test_fitness_skills_are_selected_individually_for_matching_requests(self):
        manager = SkillsManager()
        probes = {
            "fitness/fitness-assessment": "Оцени мою физическую подготовку.",
            "fitness/training-programming": (
                "Составить программу тренировок на два дня."
            ),
            "fitness/strength-training": (
                "Хочу силовые тренировки для увеличения силы."
            ),
            "fitness/functional-training": "Функциональный тренинг дома.",
            "fitness/endurance-training": "Развитие выносливости в беге.",
            "fitness/hyrox-training": "Подготовка к HYROX.",
            "fitness/mobility-flexibility": "Улучшить гибкость.",
            "fitness/exercise-technique": "Техника приседания.",
            "fitness/recovery-management": (
                "Восстановление после тренировки."
            ),
            "fitness/performance-analysis": (
                "Performance analysis of my training log."
            ),
        }
        installed = manager.list_skills(agent="fitness_coach")
        self.assertEqual(
            {skill["id"] for skill in installed},
            set(probes),
        )

        required_sections = (
            "## Назначение",
            "## Необходимые входные данные",
            "## Алгоритм",
            "## Правила принятия решений",
            "## Примеры использования",
            "## Ограничения и критерии качества",
        )
        for expected_id, request in probes.items():
            with self.subTest(skill=expected_id):
                selected = manager.select_for_request("fitness_coach", request)
                self.assertEqual(
                    [skill["id"] for skill in selected],
                    [expected_id],
                )
                for section in required_sections:
                    self.assertIn(section, selected[0]["instruction"])

        sales_skill_ids = [
            skill["id"]
            for skill in manager.select_for_request(
                "sales",
                "Составить программу тренировок.",
            )
        ]
        self.assertFalse(any(
            skill_id.startswith("fitness/")
            for skill_id in sales_skill_ids
        ))

    def test_business_skills_are_selected_individually_for_matching_requests(self):
        manager = SkillsManager()
        probes = {
            "business/idea-validation": "Проверить идею стартапа.",
            "business/market-research": (
                "Провести исследование рынка для бизнеса."
            ),
            "business/customer-discovery": (
                "Провести customer discovery для стартапа."
            ),
            "business/business-model-design": (
                "Сделай бизнес-модель для запуска стартапа."
            ),
            "business/unit-economics": (
                "Рассчитать unit economics бизнеса."
            ),
            "business/business-plan": (
                "Подготовить бизнес-план стартапа."
            ),
            "business/go-to-market-strategy": (
                "Стратегия выхода на рынок для стартапа."
            ),
            "business/competitor-analysis": (
                "Анализ конкурентов для бизнеса."
            ),
            "business/operations-planning": (
                "Описать операционные процессы компании."
            ),
            "business/business-risk-assessment": (
                "Оценить бизнес-риски запуска."
            ),
        }
        installed = manager.list_skills(agent="business")
        self.assertEqual(
            {skill["id"] for skill in installed},
            set(probes),
        )

        required_sections = (
            "## Назначение",
            "## Входные данные",
            "## Алгоритм действий",
            "## Правила принятия решений",
            "## Примеры использования",
            "## Ограничения и критерии качества",
        )
        for expected_id, request in probes.items():
            with self.subTest(skill=expected_id):
                selected = manager.select_for_request("business", request)
                self.assertEqual(
                    [skill["id"] for skill in selected],
                    [expected_id],
                )
                for section in required_sections:
                    self.assertIn(section, selected[0]["instruction"])


if __name__ == "__main__":
    unittest.main()
