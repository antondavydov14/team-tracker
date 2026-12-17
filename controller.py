"""Контроллер преобразует HTTP-запросы в вызовы модели."""
import json
import re

from model import Problem


async def dispatch(board, method, path, body):
    """Каждый маршрут возвращает код и объект для сериализации."""
    if method == "GET" and path == "/api/board":
        return 200, await board.read()
    history = re.fullmatch(r"/api/tasks/([1-9][0-9]{0,17})/history", path)
    if method == "GET" and history:
        return 200, await board.history(int(history[1]))
    change = re.fullmatch(r"/api/tasks/([1-9][0-9]{0,17})", path)
    if (method == "POST" and path == "/api/tasks") or (method == "PUT" and change):
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            raise Problem(400, "Некорректный JSON.") from None
        if method == "POST":
            return 201, await board.create(data)
        return 200, await board.edit(int(change[1]), data)
    raise Problem(404, "Маршрут не найден.")

