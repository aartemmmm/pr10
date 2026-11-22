"""Проверки параметров и операции поиска."""


class SearchService:
    """Проверять смысл параметров перед обращением к Elasticsearch."""
    def __init__(self, repository):
        """Получить инфраструктурный репозиторий поиска."""
        self.repository = repository

    def search(self, q="", category=None, minimum=None, maximum=None, page=1, size=20):
        """Проверить диапазон цены и окно страниц, убрать пробелы и выполнить поиск."""
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("Минимальная цена должна быть не больше максимальной")
        if page * size > 10000:
            raise ValueError("Запрошена слишком глубокая страница")
        return self.repository.search(q.strip(), category.strip() if category else None, minimum, maximum, page, size)

    def suggest(self, q):
        """Очистить ввод и обернуть список подсказок в ответ suggestions."""
        return {"suggestions": self.repository.suggest(q.strip())}
