"""Тесты модуля 1 — хранилища комментариев (DatabaseRepository).

Лабораторная работа №5. Студент: Агиенко Данил Алексеевич, группа 2307В2.

На каждый метод ТЗ требует минимум два тест-кейса:
успешный сценарий и ошибочный (исключение / отсутствующая запись).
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
    """Метод add: возвращает True и пишет запись в базу."""

    def test_add_returns_true(self):
        self.assertTrue(self.repository.add(1, "Vint", "Текст"))

    def test_added_record_is_readable(self):
        self.repository.add(1, "Vint", "<b>Жирный</b> текст")
        record = self.repository.get_by_id(1)
        self.assertEqual(record, {"id": 1, "name": "Vint", "message": "<b>Жирный</b> текст"})

    def test_add_duplicate_id_raises(self):
        self.repository.add(5, "Vint", "Первый")
        with self.assertRaises(DuplicateIdError):
            self.repository.add(5, "Другой", "Второй")

    def test_add_duplicate_keeps_original(self):
        self.repository.add(5, "Vint", "Первый")
        with self.assertRaises(DuplicateIdError):
            self.repository.add(5, "Другой", "Второй")
        self.assertEqual(self.repository.get_by_id(5)["message"], "Первый")

    def test_add_empty_name_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, "   ", "Текст")

    def test_add_non_string_name_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, 12345, "Текст")

    def test_add_name_of_max_length(self):
        name = "a" * MAX_NAME_LENGTH
        self.assertTrue(self.repository.add(1, name, "Текст"))

    def test_add_too_long_name_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, "a" * (MAX_NAME_LENGTH + 1), "Текст")

    def test_add_empty_message_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, "Vint", "")

    def test_add_non_string_message_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, "Vint", 12345)

    def test_add_message_of_max_length(self):
        message = "я" * MAX_MESSAGE_LENGTH
        self.assertTrue(self.repository.add(1, "Vint", message))

    def test_add_too_long_message_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(1, "Vint", "я" * (MAX_MESSAGE_LENGTH + 1))

    def test_add_negative_id_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add(-1, "Vint", "Текст")

    def test_add_not_integer_id_raises(self):
        with self.assertRaises(ValidationError):
            self.repository.add("5", "Vint", "Текст")

    def test_add_name_is_stripped(self):
        self.repository.add(1, "  Vint  ", "Текст")
        self.assertEqual(self.repository.get_by_id(1)["name"], "Vint")


class TestGetById(RepositoryTestCase):
    """Метод get_by_id: запись словарём или None."""

    def test_returns_record(self):
        self.repository.add(42, "Дарья", "Привет")
        self.assertEqual(
            self.repository.get_by_id(42),
            {"id": 42, "name": "Дарья", "message": "Привет"},
        )

    def test_returns_none_for_missing(self):
        self.assertIsNone(self.repository.get_by_id(999))

    def test_returns_none_in_empty_base(self):
        self.assertIsNone(self.repository.get_by_id(1))

    def test_raises_on_wrong_type(self):
        with self.assertRaises(ValidationError):
            self.repository.get_by_id("42")

    def test_raises_on_zero_id(self):
        with self.assertRaises(ValidationError):
            self.repository.get_by_id(0)


class TestGetByName(RepositoryTestCase):
    """Метод get_by_name: список сообщений автора."""

    def test_returns_all_messages_of_author(self):
        self.fill()
        ids = [record["id"] for record in self.repository.get_by_name("Vint")]
        self.assertEqual(ids, [101, 103])

    def test_returns_empty_list_for_unknown_author(self):
        self.fill()
        self.assertEqual(self.repository.get_by_name("Некто"), [])

    def test_empty_list_in_empty_base(self):
        self.assertEqual(self.repository.get_by_name("Vint"), [])


class TestUpdate(RepositoryTestCase):
    """Метод update: меняет текст, отсутствующий id даёт False."""

    def test_update_returns_true(self):
        self.repository.add(1, "Vint", "Старый текст")
        self.assertTrue(self.repository.update(1, "Новый текст"))

    def test_update_changes_message(self):
        self.repository.add(1, "Vint", "Старый текст")
        self.repository.update(1, "<i>Новый</i> текст")
        self.assertEqual(self.repository.get_by_id(1)["message"], "<i>Новый</i> текст")

    def test_update_keeps_author_and_id(self):
        self.repository.add(1, "Vint", "Старый текст")
        self.repository.update(1, "Новый текст")
        self.assertEqual(self.repository.get_by_id(1)["name"], "Vint")
        self.assertEqual(self.repository.get_by_id(1)["id"], 1)

    def test_update_missing_id_returns_false(self):
        self.assertFalse(self.repository.update(777, "Текст"))

    def test_update_too_long_message_raises(self):
        self.repository.add(1, "Vint", "Текст")
        with self.assertRaises(ValidationError):
            self.repository.update(1, "я" * (MAX_MESSAGE_LENGTH + 1))

    def test_update_empty_message_raises(self):
        self.repository.add(1, "Vint", "Текст")
        with self.assertRaises(ValidationError):
            self.repository.update(1, "  ")

    def test_update_does_not_touch_other_records(self):
        self.fill()
        self.repository.update(101, "Изменено")
        self.assertEqual(self.repository.get_by_id(103)["message"], "Третье сообщение")


class TestDelete(RepositoryTestCase):
    """Метод delete: удаляет запись, отсутствующий id даёт False."""

    def test_delete_returns_true(self):
        self.repository.add(1, "Vint", "Текст")
        self.assertTrue(self.repository.delete(1))

    def test_deleted_record_is_gone(self):
        self.repository.add(1, "Vint", "Текст")
        self.repository.delete(1)
        self.assertIsNone(self.repository.get_by_id(1))

    def test_delete_missing_id_returns_false(self):
        self.assertFalse(self.repository.delete(555))

    def test_delete_second_time_returns_false(self):
        self.repository.add(1, "Vint", "Текст")
        self.repository.delete(1)
        self.assertFalse(self.repository.delete(1))

    def test_delete_keeps_other_records(self):
        self.fill()
        self.repository.delete(102)
        self.assertEqual(self.repository.count(), 2)


class TestRepositoryLifecycle(unittest.TestCase):
    """Хранилище на файле, повторное открытие, контекстный менеджер."""

    def test_data_survives_reopen(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)  # закроется последним
        path = os.path.join(folder.name, "comments.db")

        first = DatabaseRepository(path)
        first.add(1, "Vint", "Текст")
        first.close()

        second = DatabaseRepository(path)
        self.addCleanup(second.close)  # закроется раньше удаления папки
        self.assertEqual(second.get_by_id(1)["name"], "Vint")

    def test_context_manager_closes_connection(self):
        with DatabaseRepository() as repository:
            repository.add(1, "Vint", "Текст")
        with self.assertRaises(Exception):
            repository.get_by_id(1)

    def test_clear_removes_all(self):
        with DatabaseRepository() as repository:
            repository.add(1, "Vint", "Текст")
            repository.add(2, "Дарья", "Текст")
            repository.clear()
            self.assertEqual(repository.count(), 0)

    def test_db_path_property(self):
        with DatabaseRepository() as repository:
            self.assertEqual(repository.db_path, ":memory:")

    def test_get_all_returns_everything_in_id_order(self):
        with DatabaseRepository() as repository:
            repository.add(30, "Дарья", "Третье")
            repository.add(10, "Vint", "Первое")
            repository.add(20, "Максим_77", "Второе")
            ids = [record["id"] for record in repository.get_all()]
            self.assertEqual(ids, [10, 20, 30])


if __name__ == "__main__":
    unittest.main()
