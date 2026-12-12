"""Profile management and the deterministic eligibility engine (approved criteria v1.2)."""

from datetime import date

import pytest

from src import auth, database, eligibility as el, profile_service as ps
from src.eligibility import NOT_SATISFIED, SATISFIED, UNKNOWN
from src.schemes import UnknownScheme, load_scheme_config
from src.seed import seed
from tests.portal_helpers import GOOD_PROFILE, new_citizen

TODAY = date(2026, 12, 8)  # the demo date


@pytest.fixture
def db():
    connection = database.connect(":memory:")
    database.create_tables(connection)
    seed(connection)
    yield connection
    connection.close()


def profile(**changes):
    return {**GOOD_PROFILE, **changes}


def states(result):
    return {c["id"]: c["state"] for c in result["criteria"]}


# --- profile ------------------------------------------------------------------------


def test_new_account_has_an_incomplete_unsaved_profile(db):
    account = new_citizen(db, profile_changes=None) if False else auth.register_citizen(db, "Priya Test", "priya@example.org", "Sunrise2026", "Sunrise2026")
    p = ps.get_profile(db, account["user_id"])
    assert not p["saved"] and not p["complete"]
    assert p["full_name"] == "Priya Test" and p["email"] == "priya@example.org"
    assert ps.completion(p)["percent"] < 100 and "Date of birth" in ps.completion(p)["missing"]


def test_saving_a_valid_profile_completes_it(db):
    account = new_citizen(db)
    p = ps.get_profile(db, account["user_id"])
    assert p["saved"] and p["complete"] and p["state"] == "Telangana (demo)"
    assert ps.completion(p) == {"done": 11, "total": 11, "percent": 100, "missing": []}


def test_profile_can_be_edited_and_there_is_only_one_row(db):
    account = new_citizen(db)
    ps.save_profile(db, account["user_id"], profile(full_name="Priya Test", district="Demo East", household_size="6"))
    p = ps.get_profile(db, account["user_id"])
    assert (p["district"], p["household_size"]) == ("Demo East", 6)
    assert db.execute("SELECT COUNT(*) FROM citizen_profiles WHERE user_id = ?", (account["user_id"],)).fetchone()[0] == 1


@pytest.mark.parametrize("field,value", [
    ("full_name", "1234"), ("date_of_birth", "not-a-date"), ("date_of_birth", "2030-01-01"),
    ("mobile", "12345"), ("pin_code", "50000"), ("pin_code", "000000"), ("district", "Atlantis"),
    ("livelihood_sector", "PIRATE"), ("household_size", "0"), ("household_size", "abc"),
    ("income_band", "B9"), ("address_line", ""), ("email", "nope")])
def test_invalid_profile_values_are_refused_and_nothing_saved(db, field, value):
    account = new_citizen(db, profile_changes=None) if False else auth.register_citizen(db, "Priya Test", "9222222222", "Sunrise2026", "Sunrise2026")
    with pytest.raises(ps.InvalidProfile) as problem:
        ps.save_profile(db, account["user_id"], profile(**{field: value}))
    assert field in problem.value.errors
    assert db.execute("SELECT COUNT(*) FROM citizen_profiles").fetchone()[0] == 0


def test_no_aadhaar_pan_or_bank_columns_exist(db):
    columns = {r[1] for r in db.execute("PRAGMA table_info(citizen_profiles)")}
    assert not {c for c in columns if any(w in c for w in ("aadhaar", "aadhar", "pan", "bank", "ifsc"))}


def test_legacy_citizen_gets_suggestions_from_the_old_record_and_nothing_saved(db):
    p = ps.get_profile(db, 101)
    assert not p["saved"] and p["date_of_birth"] and p["mobile"] == "9000000001"
    assert db.execute("SELECT COUNT(*) FROM citizen_profiles").fetchone()[0] == 0


def test_profile_is_private_to_its_owner(db):
    a = new_citizen(db)
    b = new_citizen(db, name="Second Person", login="9333333333", mobile="9333333333")
    ps.save_profile(db, b["user_id"], profile(full_name="Second Person", mobile="9333333333", district="Demo South"))
    assert ps.get_profile(db, a["user_id"])["district"] == "Demo North"
    with pytest.raises(PermissionError):
        ps.get_profile(db, 1)  # a case worker is not a citizen


def test_age_is_counted_in_whole_years_on_the_demo_date():
    assert ps.age_on("1990-12-08", TODAY) == 36 and ps.age_on("1990-12-09", TODAY) == 35
    assert ps.age_on(None) is None and ps.age_on("garbage") is None


# --- eligibility: approved criteria ---------------------------------------------------


def farmer(**changes):
    return el.evaluate("DEMO-FARM", profile(**changes), {"cultivates_land": "YES", "landholding_acres": 3}, TODAY)


def test_farmer_all_criteria_satisfied():
    r = farmer()
    assert r["outcome"] == el.PRELIMINARY_SATISFIED and set(states(r).values()) == {SATISFIED}
    assert [c["id"] for c in r["criteria"]] == ["sector", "age", "annual_household_income", "district",
                                                "cultivates_land", "landholding_acres"]


@pytest.mark.parametrize("dob,expected", [("1956-12-08", SATISFIED), ("1955-12-09", SATISFIED),   # 70 years
                                          ("1955-12-08", NOT_SATISFIED), ("1955-12-07", NOT_SATISFIED),  # 71
                                          ("2008-12-08", SATISFIED), ("2008-12-09", NOT_SATISFIED)])
def test_farmer_age_band_18_to_70_edges(dob, expected):
    assert states(farmer(date_of_birth=dob))["age"] == expected


@pytest.mark.parametrize("scheme,sector,dob,ok", [
    ("DEMO-BIZ", "SMALL_BUSINESS", "1961-12-08", SATISFIED), ("DEMO-BIZ", "SMALL_BUSINESS", "1960-12-08", NOT_SATISFIED),
    ("DEMO-LIVE", "SELF_EMPLOYED", "1966-12-08", SATISFIED), ("DEMO-LIVE", "SELF_EMPLOYED", "1965-12-08", NOT_SATISFIED)])
def test_other_scheme_age_bands(scheme, sector, dob, ok):
    r = el.evaluate(scheme, profile(livelihood_sector=sector, date_of_birth=dob, income_band="B1"), {}, TODAY)
    assert states(r)["age"] == ok


@pytest.mark.parametrize("scheme,sector,band,expected", [
    ("DEMO-FARM", "AGRICULTURE", "B2", SATISFIED), ("DEMO-FARM", "AGRICULTURE", "B3", NOT_SATISFIED),
    ("DEMO-LIVE", "SELF_EMPLOYED", "B3", SATISFIED), ("DEMO-LIVE", "SELF_EMPLOYED", "B4", NOT_SATISFIED),
    ("DEMO-BIZ", "SMALL_BUSINESS", "B4", SATISFIED), ("DEMO-BIZ", "STREET_VENDOR", "B5", NOT_SATISFIED)])
def test_income_limits_use_the_bands_exactly(scheme, sector, band, expected):
    r = el.evaluate(scheme, profile(livelihood_sector=sector, income_band=band), {}, TODAY)
    assert states(r)["annual_household_income"] == expected


def test_every_scheme_limit_falls_on_a_band_edge_so_income_is_never_unknown_for_a_band():
    config = load_scheme_config()
    for scheme in config.schemes.values():
        limit = next(c.rule.value for c in scheme.eligibility_criteria if c.id == "annual_household_income")
        assert any(b.max == limit for b in config.common.income_bands)


def test_livelihood_sector_and_district_rules():
    assert states(farmer(livelihood_sector="SMALL_BUSINESS"))["sector"] == NOT_SATISFIED
    assert states(farmer(livelihood_sector="LIVESTOCK_DAIRY"))["sector"] == NOT_SATISFIED
    assert states(farmer(district=ps.OTHER_DISTRICT))["district"] == NOT_SATISFIED
    assert states(farmer(district="Demo Central"))["district"] == SATISFIED


def test_farmer_screening_rules_and_missing_information():
    unsure = el.evaluate("DEMO-FARM", profile(), {"cultivates_land": "UNSURE", "landholding_acres": 3}, TODAY)
    assert states(unsure)["cultivates_land"] == UNKNOWN and unsure["outcome"] == el.MORE_INFO
    assert unsure["missing"][0]["id"] == "cultivates_land"
    none_given = el.evaluate("DEMO-FARM", profile(), {}, TODAY)
    assert states(none_given)["landholding_acres"] == UNKNOWN and none_given["outcome"] == el.MORE_INFO
    assert states(el.evaluate("DEMO-FARM", profile(), {"cultivates_land": "NO", "landholding_acres": 2}, TODAY))["cultivates_land"] == NOT_SATISFIED
    assert states(el.evaluate("DEMO-FARM", profile(), {"cultivates_land": "YES", "landholding_acres": 5}, TODAY))["landholding_acres"] == SATISFIED
    assert states(el.evaluate("DEMO-FARM", profile(), {"cultivates_land": "YES", "landholding_acres": 5.01}, TODAY))["landholding_acres"] == NOT_SATISFIED


def test_business_months_and_worker_limits():
    p = profile(livelihood_sector="SMALL_BUSINESS", income_band="B1")
    ok = el.evaluate("DEMO-BIZ", p, {"months_in_operation": 6, "workers_count": 10}, TODAY)
    assert ok["outcome"] == el.PRELIMINARY_SATISFIED
    bad = el.evaluate("DEMO-BIZ", p, {"months_in_operation": 5, "workers_count": 11}, TODAY)
    assert bad["unmet"] == ["months_in_operation", "workers_count"] and bad["outcome"] == el.NOT_MET


def test_livelihood_years_requirement():
    p = profile(livelihood_sector="ARTISAN_HANDICRAFT", income_band="B3")
    assert el.evaluate("DEMO-LIVE", p, {"years_in_activity": 1}, TODAY)["outcome"] == el.PRELIMINARY_SATISFIED
    assert el.evaluate("DEMO-LIVE", p, {"years_in_activity": 0}, TODAY)["unmet"] == ["years_in_activity"]
    assert el.evaluate("DEMO-LIVE", p, {}, TODAY)["outcome"] == el.MORE_INFO


def test_unmet_beats_unknown_and_missing_profile_data_is_unknown():
    r = el.evaluate("DEMO-FARM", profile(income_band="B5", date_of_birth=""), {}, TODAY)
    assert r["outcome"] == el.NOT_MET and states(r)["age"] == UNKNOWN


def test_out_of_range_answers_are_not_used():
    r = el.evaluate("DEMO-FARM", profile(), {"cultivates_land": "YES", "landholding_acres": -4}, TODAY)
    assert states(r)["landholding_acres"] == UNKNOWN


def test_evaluation_is_pure_and_repeatable():
    assert farmer() == farmer()


def test_legacy_and_unknown_schemes_cannot_be_screened():
    for scheme_id in ("AP-CLSS", "NOPE"):
        with pytest.raises(UnknownScheme):
            el.evaluate(scheme_id, profile(), {}, TODAY)


def test_result_carries_the_fictional_disclaimer():
    assert "fictional demonstration assumptions for an internship prototype" in farmer()["notice"]


# --- saved checks -------------------------------------------------------------------


def test_run_check_needs_a_complete_profile(db):
    account = auth.register_citizen(db, "Priya Test", "9444444444", "Sunrise2026", "Sunrise2026")
    with pytest.raises(el.ProfileIncomplete):
        el.run_check(db, account["user_id"], "DEMO-FARM", {})


def test_run_check_saves_result_and_it_is_private(db):
    a = new_citizen(db)
    b = new_citizen(db, name="Second Person", login="9555555555", mobile="9555555555")
    saved = el.run_check(db, a["user_id"], "DEMO-FARM", {"cultivates_land": "YES", "landholding_acres": "3", "junk": "x"})
    assert saved["outcome"] == el.PRELIMINARY_SATISFIED and saved["answers"] == {"cultivates_land": "YES", "landholding_acres": "3"}
    assert el.latest_check(db, a["user_id"], "DEMO-FARM")["check_id"] == saved["check_id"]
    assert el.latest_check(db, b["user_id"], "DEMO-FARM") is None
    assert el.get_check(db, b["user_id"], saved["check_id"]) is None


def test_profile_edit_does_not_rewrite_a_saved_check(db):
    a = new_citizen(db)
    saved = el.run_check(db, a["user_id"], "DEMO-FARM", {"cultivates_land": "YES", "landholding_acres": "3"})
    ps.save_profile(db, a["user_id"], profile(full_name="Priya Test", income_band="B6"))
    assert el.latest_check(db, a["user_id"], "DEMO-FARM")["outcome"] == saved["outcome"]
