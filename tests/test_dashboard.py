"""Tests for the dashboard's data layer and pages. All data is synthetic."""

import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from tests.nav import go, main_buttons, menu_pages, open_app

from src import dashboard_data as data
from src import database
from src.seed import seed
from src.validation import PROJECT_ROOT

APP_FILE = str(PROJECT_ROOT / "app.py")


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def seeded_file(tmp_path, monkeypatch):
    """A real database file, which the dashboard is pointed at."""
    path = tmp_path / "app.db"
    connection = database.connect(path)
    database.create_tables(connection)
    seed(connection)
    connection.close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    return path


CASE_WORKER, CASE_WORKER_2, CITIZEN, SUPERVISOR, ADMIN = 1, 2, 101, 3, 4


def scalar(db, sql, *args):
    return db.execute(sql, args).fetchone()[0]


# --- A. overview --------------------------------------------------------------------


def test_overview_numbers_match_sqlite(db):
    overview = data.get_overview(db, SUPERVISOR)
    assert overview["total_applications"] == scalar(db, "SELECT COUNT(*) FROM applications") == 75
    assert overview["open_issues"] == scalar(db, "SELECT COUNT(*) FROM issues WHERE status = 'OPEN'")
    assert overview["resolved_issues"] == scalar(
        db, "SELECT COUNT(*) FROM issues WHERE status = 'RESOLVED'")
    assert overview["overdue_applications"] == scalar(
        db, "SELECT COUNT(DISTINCT application_id) FROM issues "
            "WHERE issue_code = 'WF_STAGE_OVERDUE' AND status = 'OPEN'")


def test_overview_groups_add_up(db):
    overview = data.get_overview(db, SUPERVISOR)
    assert sum(e["applications"] for e in overview["by_use_case"]) == 75
    assert [e["applications"] for e in overview["by_use_case"]] == [15] * 5
    assert sum(overview["by_priority"].values()) == overview["open_issues"]
    assert sum(r["open_issues"] for r in overview["by_code"]) == overview["open_issues"]
    assert list(overview["by_priority"]) == ["P1", "P2", "P3", "P4"]


def test_overview_of_an_empty_database():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    connection.execute("INSERT INTO users (user_id, display_name, role) VALUES (3, 'Sup', 'SUPERVISOR')")
    overview = data.get_overview(connection, 3)
    assert overview["total_applications"] == 0 and overview["by_use_case"] == []


def test_missing_database_is_reported_without_creating_a_file(tmp_path, monkeypatch):
    path = tmp_path / "missing.db"
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    with pytest.raises(data.DatabaseUnavailable):
        data.open_database()
    assert not path.exists()


def test_database_without_tables_is_reported(tmp_path, monkeypatch):
    path = tmp_path / "empty.db"
    sqlite3.connect(path).close()
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    with pytest.raises(data.DatabaseUnavailable):
        data.open_database()


def test_overview_page_shows_live_numbers(seeded_file):
    app = open_app(APP_FILE, timeout=30)
    assert not app.exception
    values = {m.label: m.value for m in app.metric}
    db = database.connect(seeded_file)
    try:
        assigned = data.get_overview(db, CASE_WORKER)
        assert assigned["total_applications"] == 19
        assert values["Total applications"] == "19"
        assert values["Open issues"] == f"{assigned['open_issues']:,}"
        assert values["Resolved issues"] == f"{assigned['resolved_issues']:,}"
        assert values["Overdue applications"] == f"{assigned['overdue_applications']:,}"
    finally:
        db.close()


def test_app_shows_a_friendly_error_when_the_database_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "nothing.db")
    app = open_app(APP_FILE, timeout=30)
    assert not app.exception
    assert "src.seed" in app.error[0].value


# --- B. application queue -----------------------------------------------------------


def test_default_queue_lists_every_application_with_an_open_issue(db):
    rows = data.list_queue(db, SUPERVISOR)
    with_open = scalar(db, "SELECT COUNT(DISTINCT application_id) FROM issues WHERE status = 'OPEN'")
    assert len(rows) == with_open
    assert all(r["issue_status"] == "OPEN" for r in rows)
    assert [r["priority"] for r in rows] == sorted(r["priority"] for r in rows)  # P1 first


def test_search_finds_application_ids_in_any_case(db):
    assert [r["application_id"] for r in data.list_queue(db, SUPERVISOR, search=" app031 ", issue_status="All")] \
        == ["APP031"]
    assert len(data.list_queue(db, SUPERVISOR, search="APP03", issue_status="All")) == 10  # APP030-APP039
    assert data.list_queue(db, SUPERVISOR, search="ZZZ", issue_status="All") == []


def test_use_case_filter(db):
    label = "3. Bank processing delays"
    rows = data.list_queue(db, SUPERVISOR, use_case=label, issue_status="All")
    assert len(rows) == 15 and {r["use_case"] for r in rows} == {label}
    assert len(data.list_queue(db, SUPERVISOR, use_case=label)) == 12  # three were fixed


def test_stage_filter_uses_the_latest_stage(db):
    rows = data.list_queue(db, SUPERVISOR, stage="BANK_PROCESSING", issue_status="All")
    assert rows and {r["stage"] for r in rows} == {"BANK_PROCESSING"}
    expected = {a for (a,) in db.execute(
        "SELECT application_id FROM stage_events s WHERE event_type = 'STAGE_ENTERED' "
        "AND occurred_at = (SELECT MAX(occurred_at) FROM stage_events "
        "WHERE application_id = s.application_id AND event_type = 'STAGE_ENTERED') "
        "AND stage = 'BANK_PROCESSING'")}
    assert {r["application_id"] for r in rows} == expected


def test_priority_filter_shows_a_matching_issue(db):
    rows = data.list_queue(db, SUPERVISOR, priority="P1")
    assert len(rows) == scalar(db, "SELECT COUNT(DISTINCT application_id) FROM issues "
                                   "WHERE priority = 'P1' AND status = 'OPEN'")
    assert {r["priority"] for r in rows} == {"P1"}
    assert {r["issue_code"] for r in rows} == {"WF_STALL_UNEXPLAINED"}


def test_issue_status_filter(db):
    resolved = data.list_queue(db, SUPERVISOR, issue_status="Resolved")
    assert {r["issue_status"] for r in resolved} == {"RESOLVED"}
    assert len(resolved) == scalar(db, "SELECT COUNT(DISTINCT application_id) FROM issues "
                                       "WHERE status = 'RESOLVED'")
    assert len(data.list_queue(db, SUPERVISOR, issue_status="All")) == 75


def test_filters_combine(db):
    rows = data.list_queue(db, SUPERVISOR, use_case="4. Unexplained delays", stage="DEPT_SCRUTINY",
                           priority="P1", search="APP0")
    assert rows and all(r["stage"] == "DEPT_SCRUTINY" and r["priority"] == "P1" for r in rows)
    assert data.list_queue(db, SUPERVISOR, use_case="1. Expired documents", priority="P1") == []


def test_queue_row_shows_the_most_urgent_issue_and_hides_personal_details(db):
    row = data.list_queue(db, SUPERVISOR, search="APP047")[0]
    assert row["issue_code"] == "WF_STALL_UNEXPLAINED" and "(+1 more)" in row["issue"]
    assert row["owner"] == "UNKNOWN" and row["applicant"] == "CIT047"
    name = scalar(db, "SELECT name FROM applicants WHERE applicant_id = 'CIT047'")
    assert name not in str(row)


def test_queue_page_filters_work_in_the_browser_app(seeded_file):
    app = open_app(APP_FILE, timeout=30)
    go(app, "My Cases")  # the queue search is the "Search and filter" tab of My Cases
    assert not app.exception and [t.label for t in app.tabs] == ["My queue", "Search and filter", "Recovery actions"]
    db = database.connect(seeded_file)
    try:
        with_open = len(data.list_queue(db, CASE_WORKER))
        total_mine = len(data.application_ids(db, CASE_WORKER))
    finally:
        db.close()
    assert total_mine == 19
    assert any(f"**{with_open}** of {total_mine} applications" in m.value for m in app.markdown)

    app.text_input(key="queue_search").set_value("APP024").run()
    assert any(f"**1** of {total_mine}" in m.value for m in app.markdown)
    # An unassigned case (APP031) or another worker's case (APP047) must not appear.
    app.text_input(key="queue_search").set_value("APP031").run()
    assert not app.exception and any("No applications match" in x.value for x in app.info)
    app.text_input(key="queue_search").set_value("APP047").run()
    assert not app.exception and any("No applications match" in x.value for x in app.info)


# --- C. case details ----------------------------------------------------------------


def test_unknown_application_gives_none(db):
    assert data.get_case(db, "NOPE", SUPERVISOR) is None


def test_case_lists_match_the_database(db):
    for app_id in ("APP001", "APP047", "APP061", "APP075"):
        case = data.get_case(db, app_id, SUPERVISOR)
        assert len(case["issues"]) == scalar(db, "SELECT COUNT(*) FROM issues WHERE application_id = ?", app_id)
        assert len(case["events"]) == scalar(db, "SELECT COUNT(*) FROM stage_events WHERE application_id = ?", app_id)
        assert len(case["actions"]) == scalar(
            db, "SELECT COUNT(*) FROM recovery_actions r JOIN issues USING (issue_id) "
                "WHERE application_id = ?", app_id)
        assert len(case["documents"]) >= 3 - sum(i["code"] == "DOC_MISSING" for i in case["issues"])


def test_one_document_shows_all_of_its_issues(db):
    documents = {d["required_type"]: d for d in data.get_case(db, "APP061", SUPERVISOR)["documents"]}
    result = documents["INCOME_CERTIFICATE"]["validation"]
    assert "DOC_EXPIRED" in result and "DOC_NAME_MISMATCH" in result
    assert documents["INCOME_CERTIFICATE"]["has_open_issue"]
    assert documents["BANK_PASSBOOK"]["validation"] == "No issue found"


def test_replaced_document_keeps_its_history(db):
    rows = [d for d in data.get_case(db, "APP013", SUPERVISOR)["documents"]
            if d["required_type"] in ("INCOME_CERTIFICATE", "IDENTITY_PROOF", "BANK_PASSBOOK")
            and d["status"] == "REPLACED"]
    assert len(rows) == 1 and "Replaced by a newer document" in rows[0]["validation"]
    assert "DOC_EXPIRED (resolved)" in rows[0]["validation"]
    assert not any(d["has_open_issue"] for d in data.get_case(db, "APP013", SUPERVISOR)["documents"])


def test_missing_document_is_listed(db):
    missing = [d for d in data.get_case(db, "APP067", SUPERVISOR)["documents"] if d["status"] == "NOT PROVIDED"]
    assert len(missing) == 1 and missing[0]["validation"].startswith("DOC_MISSING")


def test_unrecorded_owner_and_reason_are_shown_as_not_recorded(db):
    events = data.get_case(db, "APP047", SUPERVISOR)["events"]
    assert events[-1]["owner"] == "Not recorded" and events[-1]["reason"] == "Not recorded"
    reason = data.get_case(db, "APP031", SUPERVISOR)["events"][-1]["reason"]
    assert reason != "Not recorded" and " – " in reason
    assert data.get_case(db, "APP031", SUPERVISOR)["events"][-1]["recorded_by"].startswith("Case Worker")


def test_unexplained_delay_shows_two_issues_and_one_action(db):
    case = data.get_case(db, "APP047", SUPERVISOR)
    assert sorted(i["code"] for i in case["issues"]) == ["WF_STAGE_OVERDUE", "WF_STALL_UNEXPLAINED"]
    assert [a["action_type"] for a in case["actions"]] == ["INVESTIGATE"]


def test_case_hides_personal_details(db):
    row = db.execute("SELECT * FROM applicants JOIN applications USING (applicant_id) "
                     "WHERE application_id = 'APP061'").fetchone()
    shown = str(data.get_case(db, "APP061", SUPERVISOR))
    assert row["name"] not in shown                      # only 'Aaravi D.'-style is shown
    assert row["mobile"] not in shown and row["date_of_birth"] not in shown
    assert row["bank_reference"] not in shown and row["ifsc_reference"] not in shown
    assert data.mask_name("Aaravi Demoraju") == "Aaravi D."
    assert data.mask_mobile("9000000061") == "********61"


def test_case_page_renders_every_application(seeded_file):
    app = open_app(APP_FILE, timeout=60)
    go(app, "Case Workspace")  # the full case record is the "Case record" tab of the workspace
    assert not app.exception
    options = app.selectbox(key="cw_case").options
    assert "APP001" not in options and "APP047" not in options  # unassigned and other worker excluded
    for application_id in ("APP024", "APP026", "APP028", "APP030"):
        app.selectbox(key="cw_case").set_value(application_id).run()
        assert not app.exception, application_id
        labels = [t.label for t in app.tabs]
        assert "Case record" in labels and {"Stage history", "Recovery actions"} <= set(labels)
    assert app.selectbox(key="cw_case").value == "APP030"


def test_queue_button_target_opens_that_case(seeded_file):
    from src import dashboard_pages
    app = open_app(APP_FILE, "CASE_WORKER", 30)
    app.session_state["page"] = "Case Workspace"
    app.session_state["cw_case"] = "APP024"  # assigned to caseworker 1
    app.run()
    assert not app.exception and app.selectbox(key="cw_case").value == "APP024"
    assert callable(dashboard_pages.open_case)

    # Another worker's case (APP047) cannot be opened, even when asked for directly.
    app = open_app(APP_FILE, "CASE_WORKER", 30, state={"page": "Case Workspace", "cw_case": "APP047"})
    assert not app.exception
    assert app.selectbox(key="cw_case").value != "APP047" and "APP047" not in app.selectbox(key="cw_case").options


# --- D. recovery actions ------------------------------------------------------------


def test_action_list_matches_the_database(db):
    actions = data.list_actions(db, SUPERVISOR, progress="All")
    assert len(actions) == scalar(db, "SELECT COUNT(*) FROM recovery_actions") == 97
    assert [a["priority"] for a in actions] == sorted(a["priority"] for a in actions)


def test_unexplained_delay_has_exactly_one_listed_action(db):
    mine = data.list_actions(db, CASE_WORKER_2, search="APP047", progress="All")
    assert [(a["issue_code"], a["action_type"]) for a in mine] == [("WF_STALL_UNEXPLAINED", "INVESTIGATE")]
    assert mine[0]["assigned_to"].startswith("Case Worker") and mine[0]["owner"] == "UNKNOWN"


def test_action_filters(db):
    assert {a["approval_status"] for a in data.list_actions(db, SUPERVISOR, approval_status="APPROVED")} == {"APPROVED"}
    assert len(data.list_actions(db, SUPERVISOR, approval_status="APPROVED", progress="All")) == scalar(
        db, "SELECT COUNT(*) FROM recovery_actions WHERE approval_status = 'APPROVED'")
    investigate = data.list_actions(db, SUPERVISOR, action_type="INVESTIGATE", progress="All")
    assert investigate and {a["action_type"] for a in investigate} == {"INVESTIGATE"}
    assert {a["priority"] for a in data.list_actions(db, SUPERVISOR, priority="P1", progress="All")} == {"P1"}
    open_actions = data.list_actions(db, SUPERVISOR, progress="Not completed")
    done = data.list_actions(db, SUPERVISOR, progress="Completed")
    assert len(open_actions) + len(done) == 97
    assert all(a["progress"].startswith("Completed") for a in done) and done
    assert data.list_actions(db, SUPERVISOR, search="ZZZ") == []


def test_actions_page_renders_and_filters(seeded_file):
    app = open_app(APP_FILE, timeout=30)
    go(app, "My Cases")  # the list is the "Recovery actions" tab of My Cases
    assert not app.exception and "Recovery actions" in [t.label for t in app.tabs]
    db = database.connect(seeded_file)
    try:
        mine_total = len(data.list_actions(db, CASE_WORKER))
    finally:
        db.close()
    assert mine_total > 0 and mine_total < 97
    values = {m.label: m.value for m in app.metric}
    assert values["Suggested actions"] == str(mine_total)
    assert "next milestone" not in " ".join(c.value for c in app.caption).lower()
    assert any("Case Workspace" in b.label and "Recommend" in b.label for b in app.button)

    app.text_input(key="act_search").set_value("APP024").run()
    assert any(f"of {mine_total} actions shown" in m.value for m in app.markdown)
    # Other worker's case (APP047) must not appear.
    app.text_input(key="act_search").set_value("APP047").run()
    assert not app.exception and any("No recovery actions match" in i.value for i in app.info)

    # Navigation button jumps to Case Workspace with Recommend target.
    next(b for b in app.button if b.key == "actions_go_workspace_empty").click().run()
    assert not app.exception and app.title[0].value == "Case Workspace"


def test_every_page_loads_without_an_error(seeded_file):
    app = open_app(APP_FILE, timeout=60)
    for page in ("Overview", "My Cases", "Case Workspace", "Document Reviews"):
        go(app, page)
        assert not app.exception, page
        assert not app.error, page
