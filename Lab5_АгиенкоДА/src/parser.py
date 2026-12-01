"""Модуль 2. Парсер страницы форума.

Лабораторная работа №5: автоматизированный сбор данных (парсинг)
и тестирование на Python.
Студент: Агиенко Данил Алексеевич, группа 2307В2.

Класс ForumParser собирает сообщения со страницы темы форума:
идентификатор, логин автора и текст (с сохранением HTML-разметки).

Логика разделена на две части намеренно:
    parse_page(url)  — сеть (requests), его в юнит-тестах не вызываем;
    parse_html(html) — чистая разборка, её и проверяют тесты
                       по заранее сохранённому слепку страницы.
"""

from __future__ import annotations

import re
from copy import copy
from typing import Any, Iterable

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag

from .database import DatabaseRepository, RepositoryError

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT = 15

# Идентификатор сообщения в разметке встречается в нескольких видах:
#   id="entry123456789" (4PDA, IPB), id="post_123", id="comment_123",
#   data-post="123".
_POST_ID_PATTERNS = (
    re.compile(r"^entry_?(\d+)$", re.IGNORECASE),
    re.compile(r"^post_?(\d+)$", re.IGNORECASE),
    re.compile(r"^comment_?(\d+)$", re.IGNORECASE),
    re.compile(r"^message_?(\d+)$", re.IGNORECASE),
)

# Атрибуты, где идентификатор может лежать явным числом.
# data-id намеренно не берём: этим атрибутом на форумах помечают любые
# элементы (меню, рейтинги), и парсер начал бы собирать мусор.
_POST_ID_ATTRIBUTES = ("data-post", "data-post-id", "data-comment-id")

# Классы блока с текстом сообщения — от самого точного к общему.
# postcolor — старые движки IPB, post_body — 4PDA, остальные — прочие форумы.
_TEXT_CLASSES = (
    "postcolor",
    "post_body",
    "post-message",
    "message-content",
    "comment-body",
    "message",
)
# Классы блока, в котором лежит автор сообщения.
_AUTHOR_CLASSES = (
    "post_nick",
    "normalname",
    "nickname",
    "username",
    "author",
    "post-author",
)
# Элементы внутри блока автора, которые к логину не относятся
# (иконки-глифы, кнопки меню пользователя).
_AUTHOR_IGNORED_TAGS = ("i", "svg", "img", "script", "style")

# Служебные блоки, которые не являются текстом сообщения.
_SERVICE_CLASSES = (
    "post_header_container",
    "post_header",
    "post_head",
    "post_sig",
    "post_date",
    "post_nick",
) + _AUTHOR_CLASSES

# Классы, которыми на форумах помечают блок сообщения целиком.
_POST_BLOCK_CLASSES = ("post_block", "post", "comment", "message")


class ForumParser:
    """Собирает сообщения со страницы темы форума."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self._timeout = timeout
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            }
        )

    # -- сеть ---------------------------------------------------------------

    def parse_page(self, url: str) -> list[dict]:
        """Скачивает страницу по адресу и разбирает её."""
        response = self._session.get(url, timeout=self._timeout)
        response.raise_for_status()
        if not response.encoding or response.encoding.lower() == "iso-8859-1":
            response.encoding = response.apparent_encoding or "utf-8"
        return self.parse_html(response.text)

    # -- разбор HTML --------------------------------------------------------

    def parse_html(self, html: str | bytes) -> list[dict]:
        """Разбирает HTML и возвращает список сообщений.

        Каждое сообщение — словарь {'id': int, 'name': str, 'message': str}.
        Пустая или «битая» страница даёт пустой список.
        """
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")

        parsed: list[dict] = []
        seen_ids: set[int] = set()

        for block in self._iter_post_blocks(soup):
            post_id = self._extract_id(block)
            if post_id is None or post_id in seen_ids:
                continue
            name = self._extract_author(block)
            message = self._extract_message(block)
            if not name or not message:
                continue
            seen_ids.add(post_id)
            parsed.append({"id": post_id, "name": name, "message": message})

        return parsed

    # -- внутренние помощники ----------------------------------------------

    @staticmethod
    def _iter_post_blocks(soup: BeautifulSoup) -> Iterable[Tag]:
        """Ищет блоки сообщений.

        Признаки блока: атрибут с идентификатором, id вида entry123
        или класс, которым на форумах помечают сообщение.
        """
        for tag in soup.find_all(True):
            if any(attr in tag.attrs for attr in _POST_ID_ATTRIBUTES):
                yield tag
                continue
            tag_id = tag.get("id")
            if isinstance(tag_id, str) and any(
                pattern.match(tag_id) for pattern in _POST_ID_PATTERNS
            ):
                yield tag
                continue
            classes = tag.get("class") or []
            if any(name in classes for name in _POST_BLOCK_CLASSES):
                yield tag

    @staticmethod
    def _extract_id(block: Tag) -> int | None:
        """Достаёт числовой идентификатор сообщения из атрибутов блока."""
        for attr in _POST_ID_ATTRIBUTES:
            value = block.get(attr)
            if value is not None and str(value).isdigit():
                return int(value)

        tag_id = block.get("id")
        if isinstance(tag_id, str):
            for pattern in _POST_ID_PATTERNS:
                match = pattern.match(tag_id)
                if match:
                    return int(match.group(1))

        # Идентификатор может лежать в ссылке на само сообщение: #entry123456789
        link = block.find("a", href=re.compile(r"#(?:entry|post|comment)_?\d+"))
        if link is not None:
            match = re.search(r"#(?:entry|post|comment)_?(\d+)", link["href"])
            if match:
                return int(match.group(1))
        return None

    @staticmethod
    def _clean_author(text: str) -> str:
        """Убирает из логина служебные символы: глифы-иконки, «?», пробелы."""
        cleaned = text.replace("\u1d65", " ")
        cleaned = " ".join(cleaned.split())
        return cleaned.strip(" ?;|,").strip()

    @classmethod
    def _extract_author(cls, block: Tag) -> str:
        """Достаёт логин автора сообщения.

        Приоритет — ссылка на профиль (showuser=...): рядом с логином
        на форумах часто висит иконка-глиф или значок статуса, которые
        в имя автора попадать не должны.
        """
        container = None
        for class_name in _AUTHOR_CLASSES:
            container = block.find(class_=class_name)
            if container is not None:
                break

        scope = container if container is not None else block
        profile_link = scope.find("a", href=re.compile(r"showuser=\d+"))
        if profile_link is not None:
            text = cls._tag_text(profile_link)
            if text:
                return text

        if container is not None:
            text = cls._tag_text(container)
            if text:
                return text
        return ""

    @classmethod
    def _tag_text(cls, tag: Tag) -> str:
        """Текст тега без служебных вложенных элементов (иконок и скриптов)."""
        parts = [
            str(string)
            for string in tag.find_all(string=True)
            if getattr(string.parent, "name", None) not in _AUTHOR_IGNORED_TAGS
        ]
        return cls._clean_author(" ".join(parts))

    @classmethod
    def _extract_message(cls, block: Tag) -> str:
        """Достаёт текст сообщения, сохраняя HTML-разметку."""
        for class_name in _TEXT_CLASSES:
            element = block.find(class_=class_name)
            if element is not None:
                inner_html = element.decode_contents().strip()
                if inner_html:
                    return inner_html

        # Известных классов нет — берём содержимое блока, но предварительно
        # выкидываем служебные части (автор, дата, подпись), чтобы они
        # не попадали в текст сообщения.
        copy_of_block = copy(block)
        for class_name in _SERVICE_CLASSES:
            for element in copy_of_block.find_all(class_=class_name):
                element.decompose()
        return copy_of_block.decode_contents().strip()

    # -- сохранение ---------------------------------------------------------

    def save_to_db(
        self,
        parsed_data: Iterable[dict[str, Any]],
        repository: DatabaseRepository,
    ) -> dict[str, int]:
        """Сохраняет разобранные сообщения в хранилище.

        Дубликаты и записи с неверными данными пропускаются, чтобы один
        «плохой» пост не ронял весь разбор страницы.

        Возвращает {'added': сколько добавлено, 'skipped': сколько пропущено}.
        """
        added = 0
        skipped = 0
        for item in parsed_data or []:
            try:
                repository.add(item["id"], item["name"], item["message"])
            except (RepositoryError, KeyError, TypeError):
                skipped += 1
            else:
                added += 1
        return {"added": added, "skipped": skipped}
