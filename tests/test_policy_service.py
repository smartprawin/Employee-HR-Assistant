"""Policy service: search ranking, details, no-fabrication behaviour."""

import pytest

from services.errors import NotFoundError


def test_search_leave_policy_ranks_first(policies):
    results = policies.search_hr_policies("leave policy")
    assert results
    assert results[0]["policy_id"] == "leave-policy"


def test_search_work_from_home(policies):
    results = policies.search_hr_policies("work from home")
    assert results[0]["policy_id"] == "work-from-home-policy"


def test_search_unknown_topic_returns_empty(policies):
    # No matches -> empty list (caller must say so, never fabricate a policy).
    assert policies.search_hr_policies("stock options vesting") == []


def test_search_empty_query_returns_empty(policies):
    assert policies.search_hr_policies("") == []
    assert policies.search_hr_policies("the") == []


def test_get_policy_details_returns_content(policies):
    details = policies.get_policy_details("leave-policy")
    assert details["title"] == "Leave Policy"
    assert "Casual Leave" in details["content"]


def test_get_policy_details_unknown_raises(policies):
    with pytest.raises(NotFoundError):
        policies.get_policy_details("no-such-policy")


def test_every_seeded_policy_file_exists(policies):
    for policy in policies._policies():
        assert (policies.policies_dir / policy.document_path).is_file()
