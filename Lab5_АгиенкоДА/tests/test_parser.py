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

from src.database import (  # noqa: E402
    DatabaseRepository,
    MAX_MESSAGE_LENGTH,
    MAX_NAME_LENGTH,
)
from src.parser import ForumParser  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TOPIC_PAGE = FIXTURES / "4pda_topic.html"

# Сколько сообщений в сохранённом слепке страницы.
POSTS_IN_FIXTURE = 21


def load_fixture() -> str:
    """Читает сохранённый HTML-слепок страницы темы."""
    return TOPIC_PAGE.read_text(encoding="utf-8")


class FakeResponse:
    """Подставной ответ requests: без обращения к сети."""

    def __init__(self, text: str, status_code: int = 200,
                 encoding: str | None = "utf-8") -> None:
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
    """Разбор сохранённого слепка реальной страницы темы."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = ForumParser()
        cls.messages = cls.parser.parse_html(load_fixture())

    def test_finds_all_posts_on_page(self):
        self.assertEqual(len(self.messages), POSTS_IN_FIXTURE)

    def test_first_post_fields(self):
        self.assertEqual(self.messages[0]["id"], 30559)
        self.assertEqual(self.messages[0]["name"], "tab")

    def test_post_ids_are_integers(self):
        self.assertTrue(all(isinstance(item["id"], int) for item in self.messages))

    def test_post_ids_are_unique(self):
        ids = [item["id"] for item in self.messages]
        self.assertEqual(len(ids), len(set(ids)))

    def test_posts_go_in_page_order(self):
        ids = [item["id"] for item in self.messages]
        self.assertEqual(ids, sorted(ids))

    def test_authors_of_first_posts(self):
        authors = [item["name"] for item in self.messages[:5]]
        self.assertEqual(authors, ["tab", "AstorS", "acha", "Ztrel0cK", "AstorS"])

    def test_all_authors_are_filled(self):
        for item in self.messages:
            self.assertTrue(item["name"], f"пустой автор у сообщения {item['id']}")

    def test_author_has_no_service_glyphs(self):
        # В разметке рядом с логином стоит иконка-глиф \u1d65 и «?» —
        # в имя автора они попадать не должны.
        for item in self.messages:
            self.assertNotIn("\u1d65", item["name"])
            self.assertFalse(item["name"].endswith("?"))

    def test_author_fits_column_limit(self):
        for item in self.messages:
            self.assertLessEqual(len(item["name"]), MAX_NAME_LENGTH)

    def test_message_fits_column_limit(self):
        for item in self.messages:
            self.assertLessEqual(len(item["message"]), MAX_MESSAGE_LENGTH)

    def test_message_keeps_html_markup(self):
        self.assertIn("<b>", self.messages[0]["message"])

    def test_message_keeps_links(self):
        self.assertIn("<a ", self.messages[0]["message"])

    def test_quote_block_is_kept(self):
        self.assertIn('<div class="post-block quote">', self.messages[2]["message"])

    def test_header_is_not_part_of_message(self):
        # В сообщение не должны попадать дата, номер поста и блок автора.
        for item in self.messages:
            self.assertNotIn("post_header", item["message"])
            self.assertNotIn("post_date", item["message"])
            self.assertNotIn('name="entry', item["message"])

    def test_each_message_has_all_fields(self):
        for item in self.messages:
            self.assertEqual(set(item), {"id", "name", "message"})


class TestParseHtmlEdgeCases(unittest.TestCase):
    """Пустая и «битая» страница не должны ронять парсер."""

    def setUp(self) -> None:
        self.parser = ForumParser()

    def test_empty_string(self):
        self.assertEqual(self.parser.parse_html(""), [])

    def test_none_like_input(self):
        self.assertEqual(self.parser.parse_html(None), [])

    def test_page_without_posts(self):
        html = "<html><body><h1>Тема не найдена</h1></body></html>"
        self.assertEqual(self.parser.parse_html(html), [])

    def test_broken_markup(self):
        # Незакрытые теги: парсер должен всё равно собрать сообщение.
        html = (
            '<div class="post_block" id="entry55">'
            '<div class="normalname">Vint'
            '<div class="postcolor">Текст без закрывающих тегов'
        )
        messages = self.parser.parse_html(html)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["id"], 55)
        # Из-за незакрытых тегов браузер тоже вкладывает текст в блок автора,
        # поэтому здесь проверяем только начало логина.
        self.assertTrue(messages[0]["name"].startswith("Vint"))
        self.assertIn("Текст без закрывающих тегов", messages[0]["message"])

    def test_post_without_id_is_skipped(self):
        html = (
            '<div class="post_block">'
            '<span class="normalname">Vint</span>'
            '<div class="postcolor">Текст</div></div>'
        )
        self.assertEqual(self.parser.parse_html(html), [])

    def test_post_without_text_is_skipped(self):
        html = (
            '<div class="post_block" id="entry77">'
            '<span class="normalname">Vint</span></div>'
        )
        self.assertEqual(self.parser.parse_html(html), [])

    def test_post_without_author_is_skipped(self):
        html = (
            '<div class="post_block" id="entry78">'
            '<div class="postcolor">Текст без автора</div></div>'
        )
        self.assertEqual(self.parser.parse_html(html), [])

    def test_block_with_non_numeric_data_post_is_skipped(self):
        html = (
            '<div class="post_block" data-post="abc">'
            '<span class="normalname">Vint</span>'
            '<div class="postcolor">Текст</div></div>'
        )
        self.assertEqual(self.parser.parse_html(html), [])

    def test_id_is_taken_from_link_fragment(self):
        html = (
            '<div class="post_block">'
            '<a href="/forum/index.php?showtopic=1#entry123">#123</a>'
            '<span class="normalname">Vint</span>'
            '<div class="postcolor">Текст</div></div>'
        )
        messages = self.parser.parse_html(html)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["id"], 123)

    def test_alternative_id_formats(self):
        html = (
            '<div class="post_block" data-post="901">'
            '<span class="nickname">Максим</span>'
            '<div class="postcolor">Первый</div></div>'
            '<div class="post_block" id="comment_902">'
            '<span class="nickname">Дарья</span>'
            '<div class="postcolor">Второй</div></div>'
        )
        ids = [item["id"] for item in self.parser.parse_html(html)]
        self.assertEqual(ids, [901, 902])


class TestParsePage(unittest.TestCase):
    """Сетевой метод на подставной сессии — без реального интернета."""

    def test_returns_parsed_messages(self):
        session = FakeSession(FakeResponse(load_fixture()))
        parser = ForumParser(session=session)
        messages = parser.parse_page("https://4pda.to/forum/index.php?showtopic=3208")
        self.assertEqual(len(messages), POSTS_IN_FIXTURE)

    def test_request_is_sent_with_user_agent_and_timeout(self):
        session = FakeSession(FakeResponse(load_fixture()))
        parser = ForumParser(session=session, timeout=5)
        parser.parse_page("https://example.com/topic")
        self.assertEqual(session.calls, [("https://example.com/topic", 5)])
        self.assertIn("User-Agent", session.headers)

    def test_http_error_is_raised(self):
        session = FakeSession(FakeResponse("", status_code=404))
        parser = ForumParser(session=session)
        with self.assertRaises(requests.HTTPError):
            parser.parse_page("https://example.com/missing")

    def test_encoding_is_detected_when_missing(self):
        session = FakeSession(FakeResponse(load_fixture(), encoding=None))
        parser = ForumParser(session=session)
        messages = parser.parse_page("https://example.com/topic")
        self.assertEqual(len(messages), POSTS_IN_FIXTURE)
        self.assertEqual(session.response.encoding, "utf-8")


class TestSaveToDb(unittest.TestCase):
    """Сохранение разобранных сообщений в DatabaseRepository."""

    def setUp(self) -> None:
        self.parser = ForumParser()
        self.repository = DatabaseRepository()
        self.addCleanup(self.repository.close)
        self.messages = self.parser.parse_html(load_fixture())

    def test_returns_added_counter(self):
        result = self.parser.save_to_db(self.messages, self.repository)
        self.assertEqual(result, {"added": POSTS_IN_FIXTURE, "skipped": 0})

    def test_records_are_stored(self):
        self.parser.save_to_db(self.messages, self.repository)
        self.assertEqual(self.repository.count(), POSTS_IN_FIXTURE)
        self.assertEqual(self.repository.get_by_id(30559)["name"], "tab")

    def test_message_html_is_stored_as_is(self):
        self.parser.save_to_db(self.messages, self.repository)
        message = self.repository.get_by_id(30559)["message"]
        self.assertEqual(message, self.messages[0]["message"])

    def test_repeated_save_skips_duplicates(self):
        self.parser.save_to_db(self.messages, self.repository)
        result = self.parser.save_to_db(self.messages, self.repository)
        self.assertEqual(result, {"added": 0, "skipped": POSTS_IN_FIXTURE})
        self.assertEqual(self.repository.count(), POSTS_IN_FIXTURE)

    def test_author_messages_are_searchable(self):
        self.parser.save_to_db(self.messages, self.repository)
        ids = [record["id"] for record in self.repository.get_by_name("acha")]
        self.assertEqual(ids, [30586, 30632, 30713])

    def test_broken_records_are_skipped(self):
        broken = [
            {"id": 1, "name": "Vint", "message": "Нормальное"},
            {"id": None, "name": "Битый", "message": "Текст"},
            {"id": 2, "name": "Очень длинный логин " * 30, "message": "Текст"},
            {"id": 3, "name": "Дарья"},
        ]
        result = self.parser.save_to_db(broken, self.repository)
        self.assertEqual(result, {"added": 1, "skipped": 3})
        self.assertEqual(self.repository.count(), 1)

    def test_empty_list_gives_zeroes(self):
        result = self.parser.save_to_db([], self.repository)
        self.assertEqual(result, {"added": 0, "skipped": 0})


if __name__ == "__main__":
    unittest.main()
