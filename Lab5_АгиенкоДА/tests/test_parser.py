"""Тесты модуля 2 — парсера страницы форума (ForumParser).

Лабораторная работа №5. Студент: Агиенко Данил Алексеевич, группа 2307В2.

Главное требование ТЗ: тесты не зависят от сети. Разбор идёт по заранее
сохранённому слепку реальной страницы форума 4PDA —
tests/fixtures/4pda_topic.html (тема 3208, 21 сообщение на странице).
Сетевой метод parse_page проверяется на подставной сессии (fake session).
"""

import sys
import unittest
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import DatabaseRepository  # noqa: E402
from src.parser import ForumParser  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TOPIC_PAGE = FIXTURES / "4pda_topic.html"

# Сколько сообщений в сохранённом слепке страницы.
POSTS_IN_FIXTURE = 21
TOPIC_URL = "https://4pda.to/forum/index.php?showtopic=3208"


def load_fixture() -> str:
    """Читает сохранённый HTML-слепок страницы темы."""
    return TOPIC_PAGE.read_text(encoding="utf-8")


class FakeResponse:
    """Подставной ответ requests: без обращения к сети."""

    def __init__(self, text: str, status_code: int = 200,
                 encoding: str | None = None) -> None:
        self.text = text
        self.status_code = status_code
        self.encoding = encoding
        self.apparent_encoding = "utf-8"

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")


class FakeSession:
    """Подставная сессия requests: запоминает вызовы, отдаёт готовый ответ."""

    def __init__(self, response: FakeResponse) -> None:
        self.headers: dict[str, str] = {}
        self.response = response
        self.calls: list[tuple[str, int | None]] = []

    def get(self, url: str, timeout: int | None = None) -> FakeResponse:
        self.calls.append((url, timeout))
        return self.response


class TestParseHtml(unittest.TestCase):
    """Разбор HTML (без сети) — основная часть проверок."""

    def setUp(self) -> None:
        self.parser = ForumParser()

    def test_parses_saved_page(self):
        posts = self.parser.parse_html(load_fixture())

        self.assertEqual(len(posts), POSTS_IN_FIXTURE)
        self.assertEqual(posts[0]["id"], 30559)
        self.assertEqual(posts[0]["name"], "tab")
        # идентификаторы уникальны
        self.assertEqual(len({post["id"] for post in posts}), POSTS_IN_FIXTURE)

        for post in posts:
            self.assertTrue(post["message"].strip())
            self.assertNotIn("\u1d65", post["name"])   # глиф-иконка вычищена
            self.assertFalse(post["name"].endswith("?"))
            self.assertLessEqual(len(post["name"]), 256)
            self.assertLessEqual(len(post["message"]), 8096)

        # HTML-разметка в сообщениях сохранена
        self.assertTrue(
            any("<b>" in post["message"] or "<a " in post["message"]
                for post in posts)
        )

    def test_empty_and_foreign_pages_return_empty_list(self):
        cases = (
            "",
            None,
            "<html><body><p>На странице нет сообщений</p></body></html>",
        )
        for html in cases:
            with self.subTest(html=html):
                self.assertEqual(self.parser.parse_html(html), [])

    def test_broken_and_incomplete_posts(self):
        html = """
        <html><body>
          <div data-post="abc"><span class="post_nick">Мусор</span></div>
          <div data-post="777"><div class="post_nick">Без_текста</div></div>
          <div data-post="888"><div class="post_body">Текст без автора</div></div>
          <div data-post="501"><span class="post_nick">Vint</span>
               <div class="post_body">Текст с незакрытым тегом <b>жирный
          </div>
          <div class="post_block"><a href="#entry123">ссылка</a>
               <span class="post_nick">Старый_движок</span>
               <div class="post_body">Текст сообщения</div></div>
          <div id="comment_902"><a href="/forum/index.php?showuser=5">Гость</a>
               <div class="message">Второе сообщение</div></div>
        </body></html>
        """
        posts = self.parser.parse_html(html)
        ids = {post["id"] for post in posts}

        # мусор, пост без текста и пост без автора отброшены
        self.assertEqual(ids, {123, 501, 902})
        self.assertTrue(all(post["name"] != "Мусор" for post in posts))
        for post in posts:
            self.assertTrue(post["name"])
            self.assertTrue(post["message"])


class TestParsePage(unittest.TestCase):
    """Сетевой метод — на подставной сессии, настоящих запросов нет."""

    def test_downloads_and_parses_page(self):
        session = FakeSession(FakeResponse(load_fixture()))
        parser = ForumParser(session=session)

        posts = parser.parse_page(TOPIC_URL)

        self.assertEqual(len(posts), POSTS_IN_FIXTURE)
        self.assertEqual(session.calls, [(TOPIC_URL, 15)])
        self.assertIn("User-Agent", session.headers)   # сервер не банит бота

    def test_http_error_is_raised(self):
        session = FakeSession(FakeResponse("<html></html>", status_code=404))
        parser = ForumParser(session=session)
        with self.assertRaises(requests.HTTPError):
            parser.parse_page(TOPIC_URL)


class TestSaveToDb(unittest.TestCase):
    """Сохранение разобранных сообщений в хранилище."""

    def setUp(self) -> None:
        self.parser = ForumParser()
        self.repository = DatabaseRepository()
        self.addCleanup(self.repository.close)

    def test_saves_parsed_posts(self):
        posts = self.parser.parse_html(load_fixture())

        result = self.parser.save_to_db(posts, self.repository)

        self.assertEqual(result, {"added": POSTS_IN_FIXTURE, "skipped": 0})
        self.assertEqual(self.repository.count(), POSTS_IN_FIXTURE)
        self.assertIsNotNone(self.repository.get_by_id(30559))

    def test_second_run_skips_duplicates(self):
        posts = self.parser.parse_html(load_fixture())
        self.parser.save_to_db(posts, self.repository)

        result = self.parser.save_to_db(posts, self.repository)

        self.assertEqual(result, {"added": 0, "skipped": POSTS_IN_FIXTURE})
        self.assertEqual(self.repository.count(), POSTS_IN_FIXTURE)

    def test_broken_records_are_skipped(self):
        broken = [
            {"id": 1, "name": "Vint", "message": "Нормальное сообщение"},
            {"id": 2, "name": "", "message": "Пустой автор"},
            {"name": "Без идентификатора", "message": "Текст"},
        ]

        result = self.parser.save_to_db(broken, self.repository)

        self.assertEqual(result, {"added": 1, "skipped": 2})
        self.assertEqual(self.repository.count(), 1)
        # пустой вход не ломает сохранение
        self.assertEqual(self.parser.save_to_db([], self.repository),
                         {"added": 0, "skipped": 0})


if __name__ == "__main__":
    unittest.main()
