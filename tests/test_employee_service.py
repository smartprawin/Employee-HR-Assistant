"""Employee service: retrieval, search, manager lookup, RBAC."""

import pytest

from services.errors import NotFoundError, PermissionDeniedError
from tests.conftest import ALICE, BOB, CAROL, DAVID, EVE


def test_get_own_details(employees):
    result = employees.get_employee_details(BOB, "EMP102")
    assert result["name"] == "Bob Verma"
    assert result["department_name"] == "Engineering"


def test_get_unknown_employee_raises(employees):
    with pytest.raises(NotFoundError):
        employees.get_employee_details(DAVID, "EMP999")


def test_employee_cannot_view_peer(employees):
    with pytest.raises(PermissionDeniedError):
        employees.get_employee_details(BOB, "EMP103")


def test_employee_cannot_view_other_department(employees):
    with pytest.raises(PermissionDeniedError):
        employees.get_employee_details(BOB, "EMP105")


def test_manager_can_view_direct_report(employees):
    assert employees.get_employee_details(ALICE, "EMP102")["employee_id"] == "EMP102"


def test_manager_cannot_view_non_report(employees):
    with pytest.raises(PermissionDeniedError):
        employees.get_employee_details(ALICE, "EMP105")


def test_hr_admin_can_view_anyone(employees):
    assert employees.get_employee_details(DAVID, "EMP105")["name"] == "Eve Nair"


def test_search_restricted_to_visible(employees):
    # Bob searches broadly but only ever sees himself.
    results = employees.search_employees(BOB, "")
    assert [r["employee_id"] for r in results] == ["EMP102"]


def test_search_manager_sees_self_and_reports(employees):
    results = employees.search_employees(ALICE, "a")  # matches names/emails broadly
    ids = {r["employee_id"] for r in results}
    assert ids == {"EMP101", "EMP102", "EMP103"}


def test_search_hr_admin_by_name(employees):
    results = employees.search_employees(DAVID, "Eve")
    assert [r["employee_id"] for r in results] == ["EMP105"]


def test_get_manager_details(employees):
    manager = employees.get_manager_details(BOB, "EMP102")
    assert manager["employee_id"] == "EMP101"
    assert manager["name"] == "Alice Sharma"


def test_get_manager_details_none_on_record(employees):
    with pytest.raises(NotFoundError):
        employees.get_manager_details(ALICE, "EMP101")


def test_get_manager_details_denied_for_peer(employees):
    with pytest.raises(PermissionDeniedError):
        employees.get_manager_details(CAROL, "EMP102")


def test_eve_is_employee_actor_fixture_sanity(employees):
    # Eve exists and can view herself (guards the seed/fixture against drift).
    assert employees.get_employee_details(EVE, "EMP105")["employee_id"] == "EMP105"
