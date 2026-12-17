"""Локальный HTTP-сервер учебного проекта. Запуск: python server.py --open"""
import argparse
import asyncio
from http import HTTPStatus
import json
from pathlib import Path
import webbrowser

from controller import dispatch
from model import Problem, Board
from repository import Repository

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}


async def request(reader, address, model, assets):
    """Один запрос на соединение. Ограничиваем заголовки, тело и время ожидания."""
    raw = await reader.readuntil(b"\r\n\r\n")
    first, *lines = raw[:-4].decode("latin1").split("\r\n")
    method, path, version = first.split(" ")
    headers = {}
    for line in lines:
        name, value = line.split(":", 1)
        name = name.lower().strip()
        if name in headers:
            raise Problem(400, "Повтор заголовка.")
        headers[name] = value.strip()
    if headers.get("host") != address or "transfer-encoding" in headers:
        raise Problem(400, "Используйте локальный адрес сервера.")
    if method == "GET" and path in assets:
        content, kind = assets[path]
        return 200, content, kind
    if method not in ("GET", "POST", "PUT"):
        raise Problem(405, "Метод не поддерживается.")
    if method != "GET" and headers.get("origin") != "http://" + address:
        raise Problem(403, "Источник запроса не совпадает с адресом сайта.")
    if method in ("POST", "PUT") and headers.get("content-type", "").split(";")[0] != "application/json":
        raise Problem(415, "Ожидается application/json.")
    size = int(headers.get("content-length", "0"))
    if not 0 <= size <= 4096:
        raise Problem(413, "Слишком большой запрос.")
    body = await reader.readexactly(size)
    code, data = await dispatch(model, method, path, body)
    return code, json.dumps(data, ensure_ascii=False).encode(), "application/json"


async def start(database, port=8765):
    """Подготовить ресурсы до приёма соединений и запустить цикл обработки."""
    repo = Repository(database)
    await repo.setup()
    model = Board(repo)
    assets = {k: ((ROOT / "static" / f).read_bytes(), t) for k, (f, t) in STATIC.items()}

    async def handle(reader, writer):
        address = f"{HOST}:{writer.get_extra_info('sockname')[1]}"
        try:
            try:
                result = await asyncio.wait_for(request(reader, address, model, assets), 12)
                code, payload, kind = result
            except Exception as exc:
                if isinstance(exc, Problem):
                    code, msg = exc.status, str(exc)
                elif isinstance(exc, (ValueError, asyncio.IncompleteReadError,
                                      asyncio.LimitOverrunError, TimeoutError)):
                    code, msg = 400, "Не удалось прочитать запрос."
                else:
                    print("Ошибка обработки:", type(exc).__name__)
                    code, msg = 500, "Ошибка сервера. Обновите расписание."
                payload = json.dumps({"error": msg}, ensure_ascii=False).encode()
                kind = "application/json"
            head = (f"HTTP/1.1 {code} {HTTPStatus(code).phrase}\r\n"
                    f"Content-Type: {kind}; charset=utf-8\r\nContent-Length: {len(payload)}\r\n"
                    "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
                    "Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; "
                    "object-src 'none'; base-uri 'none'\r\n"
                    f"Connection: close\r\n\r\n")
            writer.write(head.encode("ascii") + payload)
            await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()
    return await asyncio.start_server(handle, HOST, port, limit=16384)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=ROOT / "board.sqlite")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    async with await start(args.db, args.port) as server:
        url = f"http://{HOST}:{server.sockets[0].getsockname()[1]}/"
        print(url, "  Ctrl+C для остановки", flush=True)
        if args.open:
            await asyncio.to_thread(webbrowser.open, url)
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass


