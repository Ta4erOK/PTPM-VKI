"""Тесты модуля 1 — хранилища комментариев (DatabaseRepository).

Лабораторная работа №5. Студент: Агиенко Данил Алексеевич, группа 2307В2.

По ТЗ на каждый метод нужно минимум два тест-кейса: успешный сценарий
и ошибочный (исключение или отсутствующая запись).
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import (  # noqa: E402
    DatabaseRepository,
    DuplicateIdError,
    MAX_MESSAGE_LENGTH,
    MAX_NAME_LENGTH,
    ValidationError,
)


class RepositoryTestCase(unittest.TestCase):
    """Общая основа: чистая база в памяти на каждый тест."""

    def setUp(self) -> None:
        self.repository = DatabaseRepository()
        self.addCleanup(self.repository.close)

    def fill(self) -> None:
        """Три сообщения от двух авторов."""
        self.repository.add(101, "Vint", "Первое сообщение")
        self.repository.add(102, "Максим_77", "Второе сообщение")
        self.repository.add(103, "Vint", "Третье сообщение")


class TestAdd(RepositoryTestCase):
    """Метод add: вставка сообщения."""

    def test_add_returns_true_and_saves_record(self):
        self.assertTrue(self.repository.add(1, "Vint", "<b>Жирный</b> текст"))
        self.assertEqual(
            self.repository.get_by_id(1),
            {"id": 1, "name": "Vint", "message": "<b>Жирный</b> текст"},
        )

    def test_add_existing_id_raises(self):
        self.repository.add(5, "Vint", "Первый")
        with self.assertRaises(DuplicateIdError):
            self.repository.add(5, "Другой", "Второй")
        self.assertEqual(self.repository.get_by_id(5)["message"], "Первый")

    def test_add_invalid_id_raises(self):
        for comment_id in (0, -1, "5", True):
            with self.subTest(comment_id=comment_id):
                with self.assertRaises(ValidationError):
                    self.repository.add(comment_id, "Vint", "Текст")

    def test_add_invalid_name_or_message_raises(self):
        cases = (
            ("   ", "Текст"),
            (12345, "Текст"),
            ("a" * (MAX_NAME_LENGTH + 1), "Текст"),
            ("Vint", ""),
            ("Vint", 12345),
            ("Vint", "b" * (MAX_MESSAGE_LENGTH + 1)),
        )
        for name, message in cases:
            with self.subTest(name=repr(name)[:12], message=repr(message)[:12]):
                with self.assertRaises(ValidationError):
                    self.repository.add(1, name, message)
        self.assertIsNone(self.repository.get_by_id(1))


class TestGetById(RepositoryTestCase):
    """Метод get_by_id: поиск сообщения по идентификатору."""

    def test_returns_record(self):
        self.fill()
        self.assertEqual(
            self.repository.get_by_id(102),
            {"id": 102, "name": "Максим_77", "message": "Второе сообщение"},
        )

    def test_missing_id_returns_none(self):
        self.fill()
        self.assertIsNone(self.repository.get_by_id(999))


class TestGetByName(RepositoryTestCase):
    """Метод get_by_name: все сообщения автора."""

    def test_returns_all_messages_of_author(self):
        self.fill()
        # регистр не важен, порядок — по возрастанию идентификатора
        messages = self.repository.get_by_name("vint")
        self.assertEqual([record["id"] for record in messages], [101, 103])

    def test_unknown_author_returns_empty_list(self):
        self.fill()
        self.assertEqual(self.repository.get_by_name("Никого"), [])


class TestUpdate(RepositoryTestCase):
    """Метод update: изменение текста сообщения."""

    def test_updates_message(self):
        self.fill()
        self.assertTrue(self.repository.update(101, "Новый текст"))
        self.assertEqual(self.repository.get_by_id(101)["message"], "Новый текст")

    def test_missing_id_returns_false(self):
        self.fill()
        self.assertFalse(self.repository.update(999, "Новый текст"))


class TestDelete(RepositoryTestCase):
    """Метод delete: удаление сообщения."""

    def test_deletes_record(self):
        self.fill()
        self.assertTrue(self.repository.delete(102))
        self.assertIsNone(self.repository.get_by_id(102))

    def test_missing_id_returns_false(self):
        self.fill()
        self.assertFalse(self.repository.delete(999))


class TestRepositoryLifecycle(unittest.TestCase):
    """Файловая база: данные сохраняются между подключениями."""

    def test_file_database_keeps_data_after_reopen(self):
        # cleanup папки добавлен первым, поэтому выполнится последним —
        # после того как оба соединения будут закрыты (иначе на Windows
        # TemporaryDirectory падает с PermissionError).
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db_path = os.path.join(folder.name, "comments.db")

        with DatabaseRepository(db_path) as repository:
            self.assertEqual(repository.db_path, db_path)
            repository.add(1, "Vint", "Текст")
            self.assertEqual(repository.count(), 1)

        with DatabaseRepository(db_path) as reopened:
            self.assertEqual([record["id"] for record in reopened.get_all()], [1])
            reopened.clear()
            self.assertEqual(reopened.count(), 0)


if __name__ == "__main__":
    unittest.main()
