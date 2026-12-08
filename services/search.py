
class SearchService:

    def search(self, query):
        """
        Поиск информации.
        Пока используется тестовый режим.
        """

        print(f"Поисковый запрос: {query}")

        return {
            "query": query,
            "status": "not_connected",
            "results": [],
            "message": "Поисковый сервис пока не подключён."
        }
