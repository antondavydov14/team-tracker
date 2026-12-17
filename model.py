"""Правила командной доски. Даты считаются по календарю сервера."""
from datetime import date
import re

STATES = ("todo", "doing", "done")


class Problem(Exception):
    """Ожидаемая ошибка с безопасным сообщением для клиента."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def positive(value):
    """Bool тоже подкласс int, поэтому проверяем точный тип."""
    if type(value) is not int or not 1 <= value < 10**18:
        raise Problem(400, "Нужен положительный целый номер.")
    return value


def validate(data):
    """Срок может быть в прошлом для переноса незавершённых задач."""
    title = data["title"]
    if not isinstance(title, str) or not re.fullmatch(
            r"[\w .,!?()+№:«»'’/–\-]{3,80}", title.strip()):
        raise Problem(400, "Введите название от 3 до 80 символов без разметки.")
    if not any(ch.isalnum() for ch in title):
        raise Problem(400, "Добавьте в название буквы или цифры.")
    try:
        due = date.fromisoformat(data["due"])
    except (ValueError, TypeError):
        raise Problem(400, "Укажите существующую дату.") from None
    if due.isoformat() != data["due"]:
        raise Problem(400, "Формат даты ГГГГ-ММ-ДД.")
    return title.strip(), positive(data["member"]), data["due"]


class Board:
    """Сценарии модели зависят только от интерфейса хранилища."""

    def __init__(self, repository):
        self.repo = repository

    async def read(self):
        members, tasks = await self.repo.snapshot()
        today = date.today().isoformat()
        for item in tasks:
            item["late"] = item["state"] != "done" and item["due"] < today
        return dict(today=today, members=members, tasks=tasks)

    async def create(self, data):
        if type(data) is not dict or set(data) != {"title", "member", "due"}:
            raise Problem(400, "Нужны название, исполнитель и срок.")
        return await self.repo.insert(*validate(data))

    async def edit(self, key, data):
        """Изменяем все поля одной версией. Пропуски не затирают значения."""
        fields = {"title", "member", "due", "state", "version"}
        if type(data) is not dict or set(data) != fields or data["state"] not in STATES:
            raise Problem(400, "Проверьте поля и статус.")
        return await self.repo.update(positive(key), positive(data["version"]),
                                      *validate(data), data["state"])

    async def history(self, key):
        return {"events": await self.repo.events(positive(key))}

