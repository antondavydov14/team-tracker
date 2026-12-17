"""Весь SQL приложения сосредоточен здесь."""
import asyncio
import sqlite3
from contextlib import closing

from model import Problem


class Repository:
    """Каждая операция получает своё соединение в рабочем потоке."""

    def __init__(self, path):
        self.path = path

    async def _run(self, action, write=False):
        def execute():
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                with db:
                    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    return action(db)
        return await asyncio.to_thread(execute)

    async def setup(self):
        """Повторный запуск оставляет задачи на месте."""
        def prepare(db):
            db.execute("""CREATE TABLE IF NOT EXISTS members(
                id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS tasks(
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 3 AND 80),
                member INTEGER NOT NULL REFERENCES members(id),
                due TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'todo' CHECK(state IN ('todo','doing','done')),
                version INTEGER NOT NULL DEFAULT 1 CHECK(version>0))""")
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                id INTEGER PRIMARY KEY,
                task INTEGER NOT NULL REFERENCES tasks(id),
                previous TEXT, current TEXT NOT NULL,
                changed TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("CREATE INDEX IF NOT EXISTS timeline ON events(task,id)")
            db.executemany("INSERT OR IGNORE INTO members VALUES(?,?)",
                           [(1, "Антон"), (2, "Антиса"), (3, "Даниил")])
        await self._run(prepare, True)

    async def snapshot(self):
        """Обе выборки относятся к одному состоянию базы."""
        def read(db):
            members = db.execute("SELECT * FROM members ORDER BY id")
            tasks = db.execute("SELECT * FROM tasks ORDER BY due,id")
            return list(map(dict, members)), list(map(dict, tasks))
        return await self._run(read)

    @staticmethod
    def _member(db, member):
        if not db.execute("SELECT 1 FROM members WHERE id=?", (member,)).fetchone():
            raise Problem(400, "Нет такого исполнителя.")

    async def insert(self, title, member, due):
        """Карточка и первое событие сохраняются совместно."""
        def create(db):
            self._member(db, member)
            key = db.execute("INSERT INTO tasks(title,member,due) VALUES(?,?,?)",
                             (title, member, due)).lastrowid
            db.execute("INSERT INTO events(task,current) VALUES(?,'todo')", (key,))
            return {"id": key, "version": 1}
        return await self._run(create, True)

    async def update(self, key, version, title, member, due, state):
        """Старую копию отклоняем. Историю пополняем только при переходе."""
        def save(db):
            old = db.execute("SELECT state FROM tasks WHERE id=?", (key,)).fetchone()
            if old is None:
                raise Problem(404, "Задача не найдена.")
            self._member(db, member)
            result = db.execute(
                "UPDATE tasks SET title=?,member=?,due=?,state=?,version=version+1 "
                "WHERE id=? AND version=?", (title, member, due, state, key, version))
            if result.rowcount != 1:
                raise Problem(409, "Задача уже изменилась. Откройте свежую карточку.")
            if old["state"] != state:
                db.execute("INSERT INTO events(task,previous,current) VALUES(?,?,?)",
                           (key, old["state"], state))
            return {"id": key, "version": version + 1}
        return await self._run(save, True)

    async def events(self, key):
        """Первичный ключ упорядочивает и изменения в одну секунду."""
        def read(db):
            rows = db.execute("SELECT previous,current,changed FROM events "
                              "WHERE task=? ORDER BY id", (key,)).fetchall()
            if not rows:
                raise Problem(404, "История не найдена.")
            return list(map(dict, rows))
        return await self._run(read)

