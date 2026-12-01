"""Модуль 1. Хранилище комментариев форума на SQLite.

Лабораторная работа №5: автоматизированный сбор данных (парсинг)
и тестирование на Python.
Студент: Агиенко Данил Алексеевич, группа 2307В2.

Таблица comments:
    id      INTEGER PRIMARY KEY -- идентификатор сообщения с форума
    name    TEXT NOT NULL       -- логин автора, не длиннее 256 символов
    message TEXT NOT NULL       -- текст сообщения, не длиннее 8096 символов
"""

from __future__ import annotations

import sqlite3
from typing import Any, Optional

# Ограничения из технического задания.
MAX_NAME_LENGTH = 256
MAX_MESSAGE_LENGTH = 8096

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS comments (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    message TEXT NOT NULL
)
"""


class RepositoryError(Exception):
    """Базовое исключение хранилища."""


class ValidationError(RepositoryError, ValueError):
    """Переданы данные неверного типа или недопустимой длины."""


class DuplicateIdError(RepositoryError, ValueError):
    """Сообщение с таким идентификатором уже есть в базе."""


# ---------------------------------------------------------------------------
# Проверка входных данных
# ---------------------------------------------------------------------------

def validate_comment_id(comment_id: Any) -> int:
    """Проверяет идентификатор сообщения и возвращает его как int.

    bool намеренно отбрасывается: True — это не идентификатор,
    хотя формально является подклассом int.
    """
    if isinstance(comment_id, bool) or not isinstance(comment_id, int):
        raise ValidationError(
            f"Идентификатор должен быть целым числом, получено "
            f"{type(comment_id).__name__}"
        )
    if comment_id <= 0:
        raise ValidationError(
            f"Идентификатор должен быть положительным, получено {comment_id}"
        )
    return comment_id


def validate_name(name: Any) -> str:
    """Проверяет логин автора: строка, не пустая, не длиннее 256 символов."""
    if not isinstance(name, str):
        raise ValidationError(
            f"Логин должен быть строкой, получено {type(name).__name__}"
        )
    value = name.strip()
    if not value:
        raise ValidationError("Логин не может быть пустым")
    if len(value) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"Логин длиннее {MAX_NAME_LENGTH} символов "
            f"(получено {len(value)})"
        )
    return value


def validate_message(message: Any) -> str:
    """Проверяет текст сообщения: строка, не пустая, не длиннее 8096 символов.

    HTML-разметка внутри текста разрешена — сообщение хранится как есть.
    """
    if not isinstance(message, str):
        raise ValidationError(
            f"Сообщение должно быть строкой, получено {type(message).__name__}"
        )
    value = message.strip()
    if not value:
        raise ValidationError("Сообщение не может быть пустым")
    if len(value) > MAX_MESSAGE_LENGTH:
        raise ValidationError(
            f"Сообщение длиннее {MAX_MESSAGE_LENGTH} символов "
            f"(получено {len(value)})"
        )
    return value


# ---------------------------------------------------------------------------
# Хранилище
# ---------------------------------------------------------------------------

class DatabaseRepository:
    """Хранилище комментариев в базе SQLite.

    По умолчанию работает с базой в памяти (':memory:'), что удобно
    для тестов: каждый экземпляр получает чистую базу.
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        self._connection = sqlite3.connect(db_path)
        self._connection.row_factory = sqlite3.Row
        with self._connection:
            self._connection.execute(CREATE_TABLE_SQL)

    # -- служебное ---------------------------------------------------------

    @property
    def db_path(self) -> str:
        """Путь к файлу базы (или ':memory:')."""
        return self._db_path

    @staticmethod
    def _to_dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
        if row is None:
            return None
        return {"id": row["id"], "name": row["name"], "message": row["message"]}

    # -- обязательные методы ------------------------------------------------

    def get_by_id(self, comment_id: int) -> Optional[dict]:
        """Возвращает сообщение по идентификатору или None, если его нет."""
        comment_id = validate_comment_id(comment_id)
        cursor = self._connection.execute(
            "SELECT id, name, message FROM comments WHERE id = ?",
            (comment_id,),
        )
        return self._to_dict(cursor.fetchone())

    def get_by_name(self, username: str) -> list[dict]:
        """Возвращает список сообщений указанного автора (может быть пустым)."""
        name = validate_name(username)
        cursor = self._connection.execute(
            "SELECT id, name, message FROM comments "
            "WHERE name = ? COLLATE NOCASE ORDER BY id",
            (name,),
        )
        return [self._to_dict(row) for row in cursor.fetchall()]

    def add(self, comment_id: int, username: str, message: str) -> bool:
        """Добавляет сообщение. Возвращает True при успешной вставке.

        Исключения:
            ValidationError   — неверный тип или длина данных;
            DuplicateIdError  — сообщение с таким id уже существует.
        """
        comment_id = validate_comment_id(comment_id)
        name = validate_name(username)
        text = validate_message(message)
        try:
            with self._connection:
                self._connection.execute(
                    "INSERT INTO comments (id, name, message) VALUES (?, ?, ?)",
                    (comment_id, name, text),
                )
        except sqlite3.IntegrityError as error:
            raise DuplicateIdError(
                f"Сообщение с идентификатором {comment_id} уже добавлено"
            ) from error
        return True

    def update(self, comment_id: int, new_message: str) -> bool:
        """Обновляет текст сообщения.

        Возвращает True, если запись обновлена, и False, если записи с таким
        идентификатором нет (в этом случае ничего не меняется).
        """
        comment_id = validate_comment_id(comment_id)
        text = validate_message(new_message)
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE comments SET message = ? WHERE id = ?",
                (text, comment_id),
            )
        return cursor.rowcount > 0

    def delete(self, comment_id: int) -> bool:
        """Удаляет сообщение. Возвращает True, если запись была удалена."""
        comment_id = validate_comment_id(comment_id)
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM comments WHERE id = ?", (comment_id,)
            )
        return cursor.rowcount > 0

    # -- вспомогательное (для отчётов и тестов) -----------------------------

    def get_all(self) -> list[dict]:
        """Все сообщения в порядке возрастания идентификатора."""
        cursor = self._connection.execute(
            "SELECT id, name, message FROM comments ORDER BY id"
        )
        return [self._to_dict(row) for row in cursor.fetchall()]

    def count(self) -> int:
        """Количество сообщений в базе."""
        cursor = self._connection.execute("SELECT COUNT(*) AS total FROM comments")
        return int(cursor.fetchone()["total"])

    def clear(self) -> None:
        """Удаляет все сообщения."""
        with self._connection:
            self._connection.execute("DELETE FROM comments")

    # -- закрытие ----------------------------------------------------------

    def close(self) -> None:
        """Закрывает соединение с базой."""
        self._connection.close()

    def __enter__(self) -> "DatabaseRepository":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
