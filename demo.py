"""Временная доска с условными заданиями. Основная база не меняется."""
import asyncio
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import webbrowser

from model import Board
from repository import Repository
from server import start


async def demo():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "demo.sqlite"
        repo = Repository(path)
        await repo.setup()
        board = Board(repo)
        samples = [
            ("Согласовать формат ответа API", 1, -2, "done"),
            ("Проверить фильтр по исполнителю", 2, -1, "doing"),
            ("Подготовить схему базы данных", 3, 1, "todo"),
            ("Описать запуск проекта", 1, 3, "todo"),
            ("Проверить одновременные правки", 3, 2, "doing"),
            ("Собрать форму создания задачи", 2, 0, "done"),
        ]
        for title, member, offset, state in samples:
            due = (date.today() + timedelta(days=offset)).isoformat()
            fields = dict(title=title, member=member, due=due)
            item = await board.create(fields)
            if state != "todo":
                await board.edit(item["id"], dict(fields, version=1, state="doing"))
            if state == "done":
                await board.edit(item["id"], dict(fields, version=2, state="done"))
        async with await start(path, 0) as server:
            url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
            print(url, flush=True)
            if "--no-open" not in sys.argv:
                await asyncio.to_thread(webbrowser.open, url)
            await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(demo())
    except KeyboardInterrupt:
        pass

