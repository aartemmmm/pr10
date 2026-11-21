"""Проверки параметров и операции поиска."""


class SearchService:
    def __init__(self, repository):
        self.repository = repository

    def search(self, q="", category=None, minimum=None, maximum=None, page=1, size=20):
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("Минимальная цена должна быть не больше максимальной")
        if page * size > 10000:
            raise ValueError("Запрошена слишком глубокая страница")
        return self.repository.search(q.strip(), category.strip() if category else None, minimum, maximum, page, size)

    def suggest(self, q):
        return {"suggestions": self.repository.suggest(q.strip())}
