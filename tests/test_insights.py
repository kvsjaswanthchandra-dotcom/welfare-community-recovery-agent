"""The read-only dashboard figures in src/insights.py respect each role's scope."""

import pytest

from src import dashboard_data as data
from src import database, insights
from src.citizen_service import AccessDenied

CASE_WORKER, SUPERVISOR = 1, 3


@pytest.fixture
def db(seeded_file):
    connection = database.connect(seeded_file)
    yield connection
    connection.close()


def test_pipeline_counts_match_the_applications_each_role_can_see(db):
    supervisor = sum(row["applications"] for row in insights.stage_pipeline(db, SUPERVISOR))
    case_worker = sum(row["applications"] for row in insights.stage_pipeline(db, CASE_WORKER))
    assert case_worker == data.get_overview(db, CASE_WORKER)["total_applications"]
    assert supervisor >= case_worker


def test_decision_trend_is_supervisor_only(db):
    with pytest.raises(AccessDenied):
        insights.decision_trend(db, CASE_WORKER)
    trend = insights.decision_trend(db, SUPERVISOR)
    assert len(trend["weeks"]) == insights.WEEKS


def test_activity_is_limited_to_assigned_applications(db):
    _, allowed = data._visible_applications(db, CASE_WORKER)
    for item in insights.recent_activity(db, CASE_WORKER, limit=20):
        assert item["application_id"] in allowed
    assert len(insights.stage_activity(db, CASE_WORKER)) == insights.WEEKS
