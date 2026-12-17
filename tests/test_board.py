"""Проверки модели с временной SQLite и реальных HTTP-запросов."""
import asyncio
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from model import Board, Problem
from repository import Repository
from server import start


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite"
        self.repo = Repository(self.path)
        await self.repo.setup()
        self.board = Board(self.repo)
        self.data = dict(title="Проверить форму", member=2, due=date.today().isoformat())
        await self.board.create(self.data)
        self.edit = dict(self.data, state="doing", version=1)

    async def task(self):
        return (await self.board.read())["tasks"][0]

    async def events(self):
        return (await self.board.history(1))["events"]


class Rules(Base):
    async def test_creation(self):
        self.assertEqual((await self.task())["state"], "todo")
        self.assertIsNone((await self.events())[0]["previous"])

    async def test_today(self):
        self.assertFalse((await self.task())["late"])

    async def test_past_and_done(self):
        self.edit["due"] = (date.today() - timedelta(days=1)).isoformat()
        await self.board.edit(1, self.edit)
        self.assertTrue((await self.task())["late"])
        await self.board.edit(1, dict(self.edit, state="done", version=2))
        self.assertFalse((await self.task())["late"])

    async def test_bad_title(self):
        for text in ("  ", "ПЯ", "А" * 81, "<b>Отчёт</b>", None):
            with self.assertRaises(Problem):
                await self.board.create(dict(self.data, title=text))

    async def test_title_boundaries(self):
        for size in (3, 80):
            await self.board.create(dict(self.data, title="Я" * size))
        self.assertEqual(len((await self.board.read())["tasks"]), 3)

    async def test_bad_due(self):
        for due in ("2026-02-29", "20261201", None):
            with self.assertRaises(Problem):
                await self.board.create(dict(self.data, due=due))

    async def test_unknown_member(self):
        for member in (True, "2", 99):
            with self.assertRaises(Problem):
                await self.board.create(dict(self.data, member=member))

    async def test_fields(self):
        with self.assertRaises(Problem):
            await self.board.create(self.edit)

    async def test_state(self):
        with self.assertRaises(Problem):
            await self.board.edit(1, dict(self.edit, state="lost"))

    async def test_no_fake_event(self):
        await self.board.edit(1, dict(self.edit, member=3, state="todo"))
        self.assertEqual(len(await self.events()), 1)
        self.assertEqual((await self.task())["version"], 2)

    async def test_reopen(self):
        await self.board.edit(1, dict(self.edit, state="done"))
        await self.board.edit(1, dict(self.edit, version=2))
        self.assertEqual([e["current"] for e in await self.events()], ["todo", "done", "doing"])

    async def test_restart(self):
        other = Repository(self.path)
        await other.setup()
        members, tasks = await other.snapshot()
        self.assertEqual((len(members), len(tasks)), (3, 1))

    async def test_concurrent(self):
        changes = [self.board.edit(1, dict(self.edit, state=s)) for s in ("doing", "done")]
        results = await asyncio.gather(*changes, return_exceptions=True)
        self.assertEqual(sorted(r.status if isinstance(r, Problem) else 200 for r in results),
                         [200, 409])
        self.assertEqual((await self.task())["version"], 2)
        log = await self.events()
        self.assertEqual(len(log), 2)
        self.assertEqual(log[-1]["current"], (await self.task())["state"])

    async def test_apostrophe(self):
        text = "Сверить O'Brien"
        await self.board.edit(1, dict(self.edit, title=text))
        self.assertEqual((await self.task())["title"], text)


class Web(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.server = await start(self.path, 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def call(self, method, path, body=b"", origin=None, kind="application/json"):
        address = f"127.0.0.1:{self.port}"
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        origin = origin or "http://" + address
        head = (f"{method} {path} HTTP/1.1\r\nHost: {address}\r\nOrigin: {origin}\r\n"
                f"Content-Length: {len(body)}\r\nContent-Type: {kind}\r\n\r\n")
        writer.write(head.encode() + body)
        await writer.drain()
        raw = await reader.read()
        writer.close()
        await writer.wait_closed()
        return int(raw.split()[1]), json.loads(raw.split(b"\r\n\r\n")[1])

    async def test_cycle(self):
        code, result = await self.call("POST", "/api/tasks", json.dumps(self.data).encode())
        self.assertEqual((code, result["id"]), (201, 2))
        self.assertEqual((await self.call("PUT", "/api/tasks/2", json.dumps(self.edit).encode()))[0], 200)
        code, history = await self.call("GET", "/api/tasks/2/history")
        self.assertEqual((code, len(history["events"])), (200, 2))
        self.assertEqual(len((await self.call("GET", "/api/board"))[1]["tasks"]), 2)

    async def test_origin(self):
        self.assertEqual((await self.call("POST", "/api/tasks", origin="https://example.org"))[0], 403)

    async def test_wrong_media(self):
        self.assertEqual((await self.call("POST", "/api/tasks", kind="text/plain"))[0], 415)

    async def test_limit(self):
        self.assertEqual((await self.call("POST", "/api/tasks", b"x" * 4097))[0], 413)

    async def test_missing(self):
        self.assertEqual((await self.call("GET", "/api/tasks/99/history"))[0], 404)

    async def test_json(self):
        self.assertEqual((await self.call("POST", "/api/tasks", b"{"))[0], 400)

