
from .base_agent import BaseAgent


class JobAgent(BaseAgent):

    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "JobAgent"

        self.preferences = {
            "locations": ["Россия", "Таиланд", "Worldwide"],
            "work_formats": ["Удалённо", "Гибрид", "Офис"],
            "minimum_salary": 300000,
            "currency": "RUB"
        }

        self.skills = [
            "Personal Training",
            "CrossFit",
            "HYROX",
            "Triathlon",
            "Functional Training",
            "Sales Management",
            "Team Management",
            "Organization",
            "Coaching"
        ]

    def analyze_vacancy(self, vacancy):
        """
        Анализ соответствия вакансии навыкам кандидата.
        """

        required_skills = vacancy.get("skills", [])

        matching_skills = [
            skill for skill in required_skills
            if skill.lower() in [s.lower() for s in self.skills]
        ]

        return {
            "vacancy": vacancy.get("title"),
            "company": vacancy.get("company"),
            "matching_skills": matching_skills,
            "match_count": len(matching_skills),
            "salary": vacancy.get("salary"),
            "location": vacancy.get("location")
        }

    def filter_vacancies(self, vacancies):
        """
        Фильтрация вакансий по минимальной зарплате.
        """

        result = []

        for vacancy in vacancies:
            salary = vacancy.get("salary")

            if salary is None or salary >= self.preferences["minimum_salary"]:
                result.append(vacancy)

        return result

    def create_cover_letter(self, vacancy):
        """
        Подготовка основы сопроводительного письма.
        """

        return {
            "status": "draft_required",
            "position": vacancy.get("title"),
            "company": vacancy.get("company"),
            "message": "Необходимо подготовить письмо на основе требований вакансии и реального опыта кандидата."
        }

    def search_jobs(self, query):
        """
        Подготовка запроса для поискового сервиса.
        """

        return {
            "agent": self.name,
            "query": query,
            "locations": self.preferences["locations"],
            "work_formats": self.preferences["work_formats"],
            "status": "search_service_required"
        }

    def process(self, task):
        system_instruction = (
            "Ты карьерный консультант. Помогай с вакансиями, резюме, "
            "сопроводительными письмами и подготовкой к собеседованию."
        )
        return self.ai_service.generate_text(task, system_instruction)


if __name__ == "__main__":

    agent = JobAgent()

    vacancy = {
        "title": "Personal Trainer",
        "company": "Fitness Club",
        "salary": 350000,
        "location": "Moscow",
        "skills": ["CrossFit", "Coaching", "Sales"]
    }

    print(agent.analyze_vacancy(vacancy))
