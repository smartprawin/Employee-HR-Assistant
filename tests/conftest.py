"""Shared pytest fixtures: isolated in-memory-ish SQLite DB per test."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from config.settings import ROOT_DIR
from database.connection import init_db
from database.models import Actor
from database.seed_data import seed
from services.employee_service import EmployeeService
from services.leave_service import LeaveService
from services.policy_service import PolicyService


@pytest.fixture()
def conn(tmp_path: Path) -> sqlite3.Connection:
    connection = init_db(tmp_path / "test_hr.db")
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture()
def employees(conn) -> EmployeeService:
    return EmployeeService(conn)


@pytest.fixture()
def leave(conn) -> LeaveService:
    return LeaveService(conn)


@pytest.fixture()
def policies(conn) -> PolicyService:
    return PolicyService(conn, ROOT_DIR / "policies")


# Actors derived from the seed data:
#   EMP101 Alice (manager of EMP102, EMP103), EMP104 David (hr_admin)
ALICE = Actor("EMP101", "manager")
BOB = Actor("EMP102", "employee")
CAROL = Actor("EMP103", "employee")
DAVID = Actor("EMP104", "hr_admin")
EVE = Actor("EMP105", "employee")
