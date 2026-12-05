import datetime
import json
import os
import shutil
from copy import deepcopy
from importlib import import_module
from pathlib import Path

import pytest

try:
    get_password = import_module("flexiznam.config.config_tools").get_password
except ImportError:
    print("Flexiznam is not installed")
    get_password = None

import flexilims.offline as flm
from flexilims import main
from flexilims.utils import FlexilimsError, NameNotUniqueError

BASE_URL = "https://operon.thecrick.org/api/"
TEST_URL = "http://operon.thecrick.test/api/"
USERNAME = "blota"
if get_password is None:
    password = "NotDefined"
else:
    password = get_password(username=USERNAME, app="flexilims")
PROJECT_ID = "606df1ac08df4d77c72c9aa4"  # <- test_api project
MOUSE_ID = "6094f7212597df357fa24a8c"
JSON_FILE = Path(__file__).parent / "test_data.json"
IN_GITHUB_ACTIONS = os.getenv("GITHUB_ACTIONS") == "true"


@pytest.fixture
def json_copy(tmp_path):
    """A private copy of the fixture data, safe for tests to mutate/persist to."""
    target = tmp_path / "test_data.json"
    shutil.copy(JSON_FILE, target)
    return target


def _load_json(path):
    with open(path) as f:
        return json.load(f)


# --------------------------------------------------------------------------- #
# download_database
# --------------------------------------------------------------------------- #


@pytest.mark.skipif(
    IN_GITHUB_ACTIONS or get_password is None,
    reason="Test requires the Crick network and flexiznam credentials.",
)
@pytest.mark.integration
def test_download_database(tmp_path):
    from flexilims.offline import download_database

    flm_sess = main.Flexilims(USERNAME, password, PROJECT_ID, base_url=TEST_URL)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        sess_name = f"test_dl_sess_{now}"
        rec_name = f"test_dl_rec_{now}"
        temp_sess = flm_sess.post(
            datatype="session",
            name=sess_name,
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session"),
            strict_validation=False,
        )
        created_ids.append(temp_sess["id"])
        temp_rec = flm_sess.post(
            datatype="recording",
            name=rec_name,
            origin_id=temp_sess["id"],
            attributes=dict(path="test/session/recording"),
            strict_validation=False,
        )
        created_ids.append(temp_rec["id"])

        json_data = download_database(
            flm_sess, types=("mouse", "session", "recording", "dataset"), verbose=True
        )
        assert isinstance(json_data, dict)
        assert "test_mouse" in json_data
        ts = json_data["test_mouse"]["children"][sess_name]
        assert rec_name in ts["children"]

        json_path = tmp_path / "test.json"
        with open(json_path, "w") as f:
            json.dump(json_data, f)

        with open(json_path) as f:
            reloaded_data = json.load(f)

        def test_rec(dict_a, dict_b):
            """Recursively verify that two dicts are identical (ignoring origin_id)."""
            assert set(dict_a.keys()) == set(dict_b.keys())
            diffs = 0
            for k, v in dict_a.items():
                if k == "origin_id":
                    continue
                elif isinstance(v, dict):
                    diffs += test_rec(v, dict_b[k])
                elif v != dict_b[k]:
                    print(k)
                    print(type(v), type(dict_b[k]))
                    diffs += 1
            return diffs

        assert test_rec(json_data, reloaded_data) == 0
    finally:
        for ent_id in reversed(created_ids):
            try:
                flm_sess.delete(ent_id)
            except OSError:
                pass


def test_download_database_pagination():
    from flexilims.offline import download_database

    class MockFlexilimsSession:
        def __init__(self):
            # Create a list of 2500 mock datasets, with incremental dateCreated
            self.mock_data = []
            for i in range(2500):
                self.mock_data.append(
                    {
                        "id": f"ds_{i}",
                        "type": "dataset",
                        "name": f"dataset_{i}",
                        "dateCreated": 1000000 + i,
                        "origin_id": "rec_1",
                    }
                )
            # Also add a parent mouse, session, recording
            self.mock_data.append(
                {
                    "id": "mouse_1",
                    "type": "mouse",
                    "name": "test_mouse",
                    "origin_id": None,
                }
            )
            self.mock_data.append(
                {
                    "id": "sess_1",
                    "type": "session",
                    "name": "test_session",
                    "origin_id": "mouse_1",
                }
            )
            self.mock_data.append(
                {
                    "id": "rec_1",
                    "type": "recording",
                    "name": "test_recording",
                    "origin_id": "sess_1",
                }
            )

        def get(self, datatype, limit=1000, offset=0):
            # Filter the mock data by datatype and paginate with offset/limit
            items = [item for item in self.mock_data if item["type"] == datatype]
            return items[offset : offset + limit]

    mock_sess = MockFlexilimsSession()
    json_data = download_database(
        mock_sess, types=("mouse", "session", "recording", "dataset"), verbose=False
    )

    # Check that test_mouse was created at root
    assert "test_mouse" in json_data
    # Check that datasets were recursively added down the hierarchy
    sess_node = json_data["test_mouse"]["children"]["test_session"]
    rec_node = sess_node["children"]["test_recording"]
    assert "children" in rec_node
    # There should be exactly 2500 children datasets!
    assert len(rec_node["children"]) == 2500


# --------------------------------------------------------------------------- #
# Session creation / misc
# --------------------------------------------------------------------------- #


def test_token():
    tok = flm.get_token(USERNAME, password)
    assert len(tok)
    assert tok == "OFFLINE"


def test_update_token(tmp_path):
    with open(tmp_path / "test.json", "w") as f:
        json.dump({}, f)
    sess = flm.OfflineFlexilims(json_file=tmp_path / "test.json")
    sess.session.headers["Authorization"]
    # just check that it does not crash. The function does not do anything
    sess.update_token()


def test_session_creation(tmp_path):
    json_file = tmp_path / "test.json"
    with open(json_file, "w") as f:
        json.dump({}, f)
    sess = flm.OfflineFlexilims(json_file)
    assert sess.project_id is None
    sess.project_id = PROJECT_ID
    sess = flm.OfflineFlexilims(json_file, project_id=PROJECT_ID)
    assert sess.project_id == PROJECT_ID


def test_get_project_info():
    sess = flm.OfflineFlexilims(JSON_FILE)
    with pytest.raises(FlexilimsError):
        sess.get_project_info()


# --------------------------------------------------------------------------- #
# get / get_children / _find_entity
# --------------------------------------------------------------------------- #


def test_get_req():
    sess = flm.OfflineFlexilims(JSON_FILE)
    # basic test
    sess.get(datatype="session", project_id=PROJECT_ID)
    r = sess.get(datatype="recording", project_id=PROJECT_ID)
    assert len(r) >= 1
    # test project filtering: should find nothing if filtered by a different project ID
    r_wrong_project = sess.get(datatype="recording", project_id="different_project_id")
    assert len(r_wrong_project) == 0
    # test session default project_id
    sess_with_project = flm.OfflineFlexilims(JSON_FILE, project_id=PROJECT_ID)
    assert len(sess_with_project.get(datatype="recording")) >= 1
    sess_with_wrong_project = flm.OfflineFlexilims(
        JSON_FILE, project_id="different_project_id"
    )
    assert len(sess_with_wrong_project.get(datatype="recording")) == 0

    # test all filtering arguments:
    r = sess.get(
        datatype="recording",
        project_id=PROJECT_ID,
        query_key="rec_attr",
        query_value="attribute of recording",
    )
    assert len(r) == 1
    r = sess.get(datatype="dataset", project_id=PROJECT_ID, id=MOUSE_ID)
    assert len(r) == 0
    r = sess.get(datatype="dataset", project_id=PROJECT_ID, name="MOUSE_ID")
    assert len(r) == 0
    r = sess.get(datatype="mouse", project_id=PROJECT_ID, id=MOUSE_ID)
    assert len(r) == 1
    r = sess.get(datatype="dataset", project_id=PROJECT_ID, created_by="Antonin Blot")
    assert len(r) >= 1
    cutoff = 1620897685816
    r = sess.get(
        datatype="dataset",
        project_id=PROJECT_ID,
        date_created=cutoff,
        date_created_operator="gt",
    )
    r2 = sess.get(datatype="dataset", project_id=PROJECT_ID, date_created=cutoff)
    assert (len(r) == len(r2)) and all([el in r2 for el in r])
    assert all(el["dateCreated"] >= cutoff for el in r)
    r = sess.get(
        datatype="dataset",
        project_id=PROJECT_ID,
        date_created=cutoff,
        date_created_operator="lt",
    )
    assert all(el["dateCreated"] <= cutoff for el in r)
    r = sess.get(datatype="dataset", project_id=PROJECT_ID, name="test_dataset")
    assert (len(r) == 1) and (r[0]["name"] == "test_dataset")
    # test getting by name with no datatype
    r = sess.get(project_id=PROJECT_ID, name="test_dataset")
    assert (len(r) == 1) and (r[0]["name"] == "test_dataset")


def test_get_children():
    sess = flm.OfflineFlexilims(JSON_FILE)
    ch = sess.get_children(id=MOUSE_ID)
    assert len(ch) >= 1
    assert "test_session" in [c["name"] for c in ch]


def test_find_entity():
    sess = flm.OfflineFlexilims(JSON_FILE)
    mouse = sess._find_entity(MOUSE_ID)
    assert mouse["name"] == "test_mouse"
    assert mouse["id"] == MOUSE_ID
    # _find_entity must return a live reference into _json_data, not a copy,
    # since update_one mutates the object it returns in place.
    assert id(mouse) == id(sess._json_data["test_mouse"])
    assert sess._find_entity("not_a_real_id") is None


# --------------------------------------------------------------------------- #
# Caching: _flat_data / _find_entity results are cached until data changes
# --------------------------------------------------------------------------- #


def test_flat_data_is_cached():
    sess = flm.OfflineFlexilims(JSON_FILE)
    first = sess._flat_data()
    second = sess._flat_data()
    assert first is second, "_flat_data should return the cached list, not rebuild it"

    first_wc = sess._flat_data(keep_children=True)
    second_wc = sess._flat_data(keep_children=True)
    assert first_wc is second_wc
    # the two variants (with/without children) are cached independently
    assert first is not first_wc


def test_find_entity_index_is_built_once():
    sess = flm.OfflineFlexilims(JSON_FILE)
    assert sess._entity_index is None
    mouse = sess._find_entity(MOUSE_ID)
    index = sess._entity_index
    assert index is not None
    again = sess._find_entity(MOUSE_ID)
    assert sess._entity_index is index, "index should not be rebuilt on a second call"
    assert again is mouse


def test_cache_invalidated_on_json_file_reload(json_copy):
    sess = flm.OfflineFlexilims(json_copy)
    cached = sess._flat_data()
    sess._find_entity(MOUSE_ID)
    assert sess._entity_index is not None

    # reassigning json_file reloads from disk and must reset every cache
    sess.json_file = sess.json_file
    assert sess._flat_cache is None
    assert sess._flat_cache_with_children is None
    assert sess._entity_index is None

    refreshed = sess._flat_data()
    assert refreshed == cached
    assert refreshed is not cached


def test_cache_invalidated_by_update_one():
    sess = flm.OfflineFlexilims(JSON_FILE)
    cached = sess._flat_data()

    sess.update_one(
        id=MOUSE_ID, attributes=dict(animal_name="Tom"), strict_validation=False
    )
    assert sess._flat_cache is None
    assert sess._flat_cache_with_children is None

    refreshed = sess._flat_data()
    assert refreshed is not cached
    updated = [el for el in refreshed if el["id"] == MOUSE_ID][0]
    assert updated["attributes"]["animal_name"] == "Tom"


def test_cache_invalidated_by_post():
    sess = flm.OfflineFlexilims(JSON_FILE)
    cached_flat = sess._flat_data()
    sess._find_entity(MOUSE_ID)
    assert sess._entity_index is not None

    new_entity = sess.post(
        datatype="session", name="cache_invalidation_test", attributes=dict(path="x")
    )
    assert sess._flat_cache is None
    assert sess._entity_index is None

    refreshed = sess._flat_data()
    assert refreshed is not cached_flat
    assert any(el["id"] == new_entity["id"] for el in refreshed)
    assert sess._find_entity(new_entity["id"]) is not None


# --------------------------------------------------------------------------- #
# update_one
# --------------------------------------------------------------------------- #


def test_update_one():
    sess = flm.OfflineFlexilims(JSON_FILE)
    original = sess.get(datatype="recording", name="test_recording")[0]
    ori_data = sess._find_entity(original["id"])

    orid = original.get("origin_id", None)
    entity_id = original["id"]
    # update nothing
    rep = sess.update_one(id=entity_id, datatype="recording", strict_validation=False)
    assert rep == ori_data
    # update attributes
    rep = sess.update_one(
        id=entity_id,
        datatype="recording",
        strict_validation=False,
        attributes=dict(test_uniq="new_test"),
    )
    assert rep["attributes"]["test_uniq"] == "new_test"

    rep = sess.update_one(
        id=entity_id,
        datatype="recording",
        strict_validation=False,
        allow_nulls=False,
        attributes=dict(
            nested=dict(level="new_test"),
            list=["a", 1],
            number=12,
            nan="NaN",
            empty="",
        ),
    )
    assert isinstance(rep["attributes"]["nested"], dict)
    assert rep["attributes"]["nested"]["level"] == "new_test"
    assert rep["attributes"]["nan"] == "NaN"
    assert len(rep["attributes"]["list"]) == 2
    assert isinstance(rep["attributes"]["number"], int)

    # test a weird nesting with empty structures and nones
    nested = dict(
        sublvl=dict(o=1, none=None), empty_lvl=[], list_list=[1, [], ["o", None]]
    )
    listofdict = [dict(a=2), [dict()], (1, None), (dict(t=([], (None, 1))))]
    sess.update_one(
        id=entity_id,
        datatype="recording",
        strict_validation=False,
        allow_nulls=True,
        attributes=dict(nested=nested, listofdict=listofdict),
    )
    get = sess.get(datatype="recording", id=entity_id)[0]["attributes"]
    assert isinstance(get["nested"], dict)
    assert isinstance(get["nested"]["sublvl"], dict)
    assert get["nested"]["empty_lvl"] == []
    assert get["nested"]["sublvl"]["none"] is None
    assert isinstance(get["listofdict"], list)
    for element, expected_type in zip(get["listofdict"], [dict, list, list, dict]):
        assert isinstance(element, expected_type)
    assert get["listofdict"][1][0] == {}
    assert get["listofdict"][2][1] is None
    assert get["listofdict"][3]["t"][0] == []
    assert get["listofdict"][3]["t"][1][0] is None

    # when allow_nulls is False, top-level '' is ignored while explicit None, {}, []
    # are preserved
    rep = sess.update_one(
        id=entity_id,
        datatype="recording",
        strict_validation=False,
        allow_nulls=False,
        attributes=dict(
            test_unique=21,
            nan="",
            explicit_none=None,
            empty_dict={},
            empty_list=[],
        ),
    )
    assert rep["attributes"]["nan"] == "NaN"
    assert rep["attributes"]["explicit_none"] is None
    assert rep["attributes"]["empty_dict"] == {}
    assert rep["attributes"]["empty_list"] == []
    # When allow_nulls is True, top-level '' turns into None
    rep = sess.update_one(
        id=entity_id,
        datatype="recording",
        strict_validation=False,
        allow_nulls=True,
        attributes=dict(number="", nan="", path="d"),
    )
    assert rep["attributes"]["nan"] is None
    assert rep["attributes"]["number"] is None

    # update name only
    rep = sess.update_one(
        id=entity_id,
        name="R101501_new_name",
        datatype="recording",
        strict_validation=False,
    )
    assert rep["name"] == "R101501_new_name"
    sess.update_one(
        id=entity_id,
        name=original["name"],
        datatype="recording",
        strict_validation=False,
    )

    # update origin_id only (this is deliberately fragile offline, hence the warning)
    with pytest.warns(UserWarning, match="origin_id"):
        rep = sess.update_one(
            id=entity_id,
            origin_id=MOUSE_ID,
            datatype="recording",
            strict_validation=False,
        )
    assert rep["origin_id"] == MOUSE_ID
    # put back original id
    with pytest.warns(UserWarning, match="origin_id"):
        rep = sess.update_one(
            id=entity_id, origin_id=orid, datatype="recording", strict_validation=False
        )
    assert rep["origin_id"] == orid

    # datatype mismatch should raise
    with pytest.raises(AssertionError):
        sess.update_one(id=entity_id, datatype="dataset", strict_validation=False)


def test_update_one_persists_to_file_only_when_editable(json_copy):
    """`edit_file` controls whether update_one writes through to disk, and
    sessions never see each other's in-memory-only changes."""
    ram_only_session = flm.OfflineFlexilims(json_copy)
    original = ram_only_session.get(datatype="recording", name="test_recording")[0]

    ram_only_session.update_one(
        id=original["id"],
        attributes=dict(test_write="ram_only"),
        strict_validation=False,
    )
    on_disk = _load_json(json_copy)
    recording_on_disk = on_disk["test_mouse"]["children"]["test_session"]["children"][
        "test_recording"
    ]
    assert "test_write" not in recording_on_disk["attributes"]

    editable_session = flm.OfflineFlexilims(json_copy, edit_file=True)
    editable_session.update_one(
        id=original["id"],
        attributes=dict(test_write="written"),
        strict_validation=False,
    )
    on_disk = _load_json(json_copy)
    recording_on_disk = on_disk["test_mouse"]["children"]["test_session"]["children"][
        "test_recording"
    ]
    assert recording_on_disk["attributes"]["test_write"] == "written"

    # a fresh session reloading the same file sees the persisted change ...
    reloaded_session = flm.OfflineFlexilims(json_copy)
    reloaded = reloaded_session.get(datatype="recording", id=original["id"])[0]
    assert reloaded["attributes"]["test_write"] == "written"

    # ... while the RAM-only session still holds its own, un-persisted value
    ram_only_current = ram_only_session.get(datatype="recording", id=original["id"])[0]
    assert ram_only_current["attributes"]["test_write"] == "ram_only"


# --------------------------------------------------------------------------- #
# post
# --------------------------------------------------------------------------- #


def test_post_req():
    sess = flm.OfflineFlexilims(JSON_FILE)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    rep = sess.post(
        datatype="session",
        name="test_ran_on_%s" % now,
        attributes=dict(path="test/session"),
    )
    rep = sess.post(
        datatype="recording",
        name="test_ran_on_%s_with_origin" % now,
        attributes=dict(session=rep["id"], trial=1, path="test/session/recording"),
        origin_id=MOUSE_ID,
        strict_validation=False,
    )
    datatypes = dict(
        dataset_type="camera",
        path="random",
        int=12,
        float=12.1,
        list=[0, 1],
        tuple=(0, 1),
        dict=dict(o=2),
        bool=False,
        empty_dict=dict(),
        empty_list=[],
        empty_str="",
    )

    sess.post(
        datatype="dataset",
        name="test_ran_on_%s_dataset" % now,
        attributes=datatypes,
        origin_id=rep["id"],
        strict_validation=False,
    )
    gt = sess.get(datatype="dataset", name="test_ran_on_%s_dataset" % now)[0][
        "attributes"
    ]
    transformed = dict(tuple=[])
    for k, v in gt.items():
        if k in transformed:
            expected = type(transformed[k])
        else:
            expected = type(datatypes[k])
        assert isinstance(v, expected)


def test_post_null():
    sess = flm.OfflineFlexilims(JSON_FILE)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    rep = sess.post(
        datatype="session",
        name="test_ran_on_%s" % now,
        attributes=dict(
            path="none", empty="", none=None, nan=float("nan"), null="null"
        ),
        strict_validation=False,
    )
    assert rep["attributes"]["empty"] == ""
    assert rep["attributes"]["none"] is None
    assert rep["attributes"]["nan"] is None
    assert rep["attributes"]["null"] == "null"


def test_post_and_update_reject_inf():
    sess = flm.OfflineFlexilims(JSON_FILE)
    n_entities = len(sess._flat_data())
    mouse = sess._find_entity(MOUSE_ID)
    assert mouse is not None
    mouse_attrs = deepcopy(mouse["attributes"])
    for bad in (float("inf"), float("-inf")):
        with pytest.raises(FlexilimsError):
            sess.post(
                datatype="session",
                name="test_inf",
                attributes=dict(path="none", bad=bad),
                strict_validation=False,
            )
        with pytest.raises(FlexilimsError):
            sess.update_one(
                id=MOUSE_ID,
                datatype="mouse",
                attributes=dict(bad={"nested": [bad]}),
                strict_validation=False,
            )
    # Nothing was written
    assert len(sess._flat_data()) == n_entities
    mouse = sess._find_entity(MOUSE_ID)
    assert mouse is not None
    assert mouse["attributes"] == mouse_attrs


def test_update_many_not_implemented():
    sess = flm.OfflineFlexilims(JSON_FILE)
    with pytest.raises(NotImplementedError):
        sess.update_many([])


def test_get_limit_cross_project_and_multi_query():
    sess = flm.OfflineFlexilims(JSON_FILE, project_id="different_project_id")
    # project_id mismatch returns nothing unless cross_project_entity=True
    assert len(sess.get(datatype="recording")) == 0
    assert len(sess.get(datatype="recording", cross_project_entity=True)) == 1

    # limit and offset paginate results
    all_entries = sess.get(cross_project_entity=True)
    assert len(all_entries) >= 3
    assert len(sess.get(cross_project_entity=True, limit=2)) == 2
    assert len(sess.get(cross_project_entity=True, limit=0)) == 0
    page1 = sess.get(cross_project_entity=True, limit=2, offset=0)
    page2 = sess.get(cross_project_entity=True, limit=2, offset=2)
    assert [e["id"] for e in page1 + page2] == [e["id"] for e in all_entries[:4]]
    assert sess.get(cross_project_entity=True, offset=999) == []
    with pytest.raises(FlexilimsError, match="offset"):
        sess.get(cross_project_entity=True, offset=-1)

    # multi-attribute query_key / query_value (AND semantics)
    sess_proj = flm.OfflineFlexilims(JSON_FILE, project_id=PROJECT_ID)
    r = sess_proj.get(
        datatype="recording",
        query_key=["rec_attr", "path"],
        query_value=["attribute of recording", "test/session/recording"],
    )
    assert len(r) == 1
    r_miss = sess_proj.get(
        datatype="recording",
        query_key=["rec_attr", "path"],
        query_value=["attribute of recording", "wrong/path"],
    )
    assert len(r_miss) == 0
    with pytest.raises(FlexilimsError):
        sess_proj.get(
            datatype="recording",
            query_key=["rec_attr", "path"],
            query_value=["only_one"],
        )


def test_removed_and_deprecated_params():
    sess = flm.OfflineFlexilims(JSON_FILE)
    # other_relations was removed from post() (online and offline)
    with pytest.raises(TypeError, match="other_relations"):
        sess.post(
            datatype="session",
            name="bad_param_test",
            attributes={},
            other_relations="x",  # ty: ignore[unknown-argument]
        )
    assert "other_relations" not in main.Flexilims.post.__code__.co_varnames

    # project_id in update_one emits DeprecationWarning
    with pytest.warns(DeprecationWarning, match="project_id"):
        sess.update_one(
            id=MOUSE_ID,
            datatype="mouse",
            project_id=PROJECT_ID,
        )


def test_post_duplicate_name_does_not_overwrite(json_copy):
    sess = flm.OfflineFlexilims(json_copy, edit_file=True)
    assert len(sess.get_children(MOUSE_ID)) == 1

    # Duplicate root name must fail and leave existing entity + children intact
    with pytest.raises(NameNotUniqueError, match="already exist in the project "):
        sess.post(datatype="mouse", name="test_mouse", attributes={})
    assert len(sess.get_children(MOUSE_ID)) == 1
    assert "test_session" in _load_json(json_copy)["test_mouse"]["children"]

    # Duplicate child name must also fail
    with pytest.raises(NameNotUniqueError, match="already exist in the project "):
        sess.post(
            datatype="session",
            name="test_session",
            origin_id=MOUSE_ID,
            attributes={},
        )


def test_get_returns_dicts_none_origin_and_handles_empty(tmp_path):
    sess = flm.OfflineFlexilims(JSON_FILE)

    # query_key returns list of dicts, not pandas Series
    r = sess.get(
        datatype="recording",
        project_id=PROJECT_ID,
        query_key="rec_attr",
        query_value="attribute of recording",
    )
    assert len(r) == 1
    assert isinstance(r[0], dict)

    # Root entities have origin_id=None, not NaN
    mice = sess.get(datatype="mouse", project_id=PROJECT_ID)
    assert len(mice) == 1
    assert mice[0]["origin_id"] is None

    # Empty JSON file returns [] without KeyError
    empty_file = tmp_path / "empty.json"
    empty_file.write_text("{}")
    empty_sess = flm.OfflineFlexilims(empty_file)
    assert empty_sess.get(datatype="mouse") == []


def test_cache_and_db_protected_from_caller_mutation():
    sess = flm.OfflineFlexilims(JSON_FILE)
    res1 = sess.get(datatype="mouse", id=MOUSE_ID)
    res1[0]["attributes"]["animal_name"] = "MUTATED"

    res2 = sess.get(datatype="mouse", id=MOUSE_ID)
    assert res2[0]["attributes"]["animal_name"] == "Jerry"

    updated = sess.update_one(
        id=MOUSE_ID, attributes={"animal_name": "Spike"}, strict_validation=False
    )
    updated["attributes"]["animal_name"] = "MUTATED_AGAIN"
    assert sess.get(datatype="mouse", id=MOUSE_ID)[0]["attributes"]["animal_name"] == (
        "Spike"
    )

    created = sess.post(
        datatype="mouse", name="fresh_mouse", attributes={"animal_name": "Nibbles"}
    )
    created["attributes"]["animal_name"] = "MUTATED_POST"
    assert (
        sess.get(datatype="mouse", name="fresh_mouse")[0]["attributes"]["animal_name"]
        == "Nibbles"
    )


def test_unknown_id_raises_flexilims_error():
    sess = flm.OfflineFlexilims(JSON_FILE)
    with pytest.raises(FlexilimsError, match="not found"):
        sess.update_one(id="nope")
    with pytest.raises(FlexilimsError, match="not found"):
        sess.post(datatype="session", name="orphan", origin_id="nope", attributes={})
    with pytest.raises(FlexilimsError, match="not found"):
        sess.get_children("nope")


def test_post_root_has_none_origin_id_and_update_missing_attributes(tmp_path):
    db_file = tmp_path / "minimal.json"
    db_file.write_text(
        json.dumps({"m0": {"id": "1", "type": "mouse", "name": "m0", "project": "p1"}})
    )
    sess = flm.OfflineFlexilims(db_file)
    created = sess.post(datatype="mouse", name="m1", attributes={})
    assert "origin_id" in created
    assert created["origin_id"] is None

    # Entity without an "attributes" key can still be updated
    updated = sess.update_one(id="1", attributes={"note": "added"})
    assert updated["attributes"]["note"] == "added"


def test_update_one_rename_rekeys_and_checks_uniqueness(json_copy):
    sess = flm.OfflineFlexilims(json_copy, edit_file=True)
    sess.update_one(id=MOUSE_ID, name="renamed_mouse", datatype="mouse")

    assert "renamed_mouse" in sess._json_data
    assert "test_mouse" not in sess._json_data
    on_disk = _load_json(json_copy)
    assert "renamed_mouse" in on_disk
    assert "test_mouse" not in on_disk

    # Renaming to an existing name raises FlexilimsError
    with pytest.raises(NameNotUniqueError, match="already exist in the project "):
        sess.update_one(id=MOUSE_ID, name="test_session", datatype="mouse")


def test_update_one_rename_does_not_overwrite_other_project_root(tmp_path):
    db_file = tmp_path / "multi_project.json"
    db_file.write_text(
        json.dumps(
            {
                "a": {"id": "1", "type": "mouse", "name": "a", "project": "p1"},
                "b": {"id": "2", "type": "mouse", "name": "b", "project": "p2"},
            }
        )
    )
    sess = flm.OfflineFlexilims(db_file)
    with pytest.raises(NameNotUniqueError, match="already exist in the project "):
        sess.update_one(id="1", name="b", datatype="mouse")
    assert set(sess._json_data.keys()) == {"a", "b"}
    assert sess._find_entity("1")["name"] == "a"
    assert sess._find_entity("2")["name"] == "b"


def test_update_one_and_post_nested_flags_and_attr_validation():
    sess = flm.OfflineFlexilims(JSON_FILE)
    rec = sess.get(datatype="recording", name="test_recording")[0]

    # Invalid attribute name inside attributes is caught
    with pytest.raises(FlexilimsError):
        sess.update_one(
            id=rec["id"],
            datatype="recording",
            attributes={"bad.name": 1},
            strict_validation=False,
        )

    # Under allow_nulls=False, top-level "" is ignored while nested "" is preserved
    # (matching Operon)
    rep = sess.update_one(
        id=rec["id"],
        datatype="recording",
        allow_nulls=False,
        attributes={"top_empty": "", "nested": {"keep": 1, "drop_empty": ""}},
        strict_validation=False,
    )
    assert "top_empty" not in rep["attributes"]
    assert rep["attributes"]["nested"] == {"keep": 1, "drop_empty": ""}

    # post forwards allow_strings=True to nested dicts
    created = sess.post(
        datatype="session",
        name="nested_empty_str_session",
        attributes={"nested": {"empty_str": ""}},
        strict_validation=False,
    )
    assert created["attributes"]["nested"]["empty_str"] == ""


def test_download_database_offset_pagination_and_orphans(caplog):
    from flexilims.offline import download_database

    class UnsortedOffsetSession:
        def __init__(self):
            # Reverse-ordered and missing dateCreated to verify offset pagination
            # does not depend on dateCreated or sort order
            self.items = [
                {"id": "m1", "type": "mouse", "name": "m1", "origin_id": None},
                *[
                    {
                        "id": f"d_{i}",
                        "type": "dataset",
                        "name": f"d_{i}",
                        "origin_id": "m1",
                    }
                    for i in reversed(range(1500))
                ],
            ]

        def get(self, datatype, limit=1000, offset=0):
            items = [it for it in self.items if it["type"] == datatype]
            return items[offset : offset + limit]

    db = download_database(
        UnsortedOffsetSession(), types=("mouse", "dataset"), verbose=False
    )
    assert db["m1"]["origin_id"] is None
    assert len(db["m1"]["children"]) == 1500

    # Downloading child without parent logs a warning (does not raise under -W error)
    with caplog.at_level("WARNING", logger="flexilims.offline"):
        orphan_db = download_database(
            UnsortedOffsetSession(), types=("dataset",), verbose=False
        )
    assert orphan_db == {}
    assert "1500 downloaded entities" in caplog.text
    assert "omitted from the hierarchy" in caplog.text

    # Orphan count includes descendants of an omitted parent
    class NestedOrphanSession:
        def get(self, datatype, **kwargs):
            data = {
                "session": [
                    {"id": "s1", "type": "session", "name": "s1", "origin_id": "m_gone"}
                ],
                "recording": [
                    {"id": "r1", "type": "recording", "name": "r1", "origin_id": "s1"}
                ],
            }
            return data.get(datatype, [])

    caplog.clear()
    with caplog.at_level("WARNING", logger="flexilims.offline"):
        nested_orphan_db = download_database(
            NestedOrphanSession(), types=("session", "recording"), verbose=False
        )
    assert nested_orphan_db == {}
    assert "2 downloaded entities" in caplog.text

    # Empty download returns {}
    class EmptySession:
        def get(self, datatype, **kwargs):
            return []

    assert download_database(EmptySession(), types=("mouse",), verbose=False) == {}

    # Server ignoring offset (repeating the same 1000 items) stops instead of looping
    class StuckPaginationSession:
        def __init__(self):
            self.calls = 0
            self.page = [
                {"id": f"m_{i}", "type": "mouse", "name": f"m_{i}", "origin_id": None}
                for i in range(1000)
            ]

        def get(self, datatype, limit=1000, offset=0):
            self.calls += 1
            return self.page

    stuck_sess = StuckPaginationSession()
    caplog.clear()
    with caplog.at_level("WARNING", logger="flexilims.offline"):
        stuck_db = download_database(stuck_sess, types=("mouse",), verbose=False)
    assert stuck_sess.calls == 2
    assert len(stuck_db) == 1000
    assert "avoid an infinite loop" in caplog.text


def test_duplicate_name_error_matches_online_api(json_copy):
    """flexiznam detects duplicates by catching OSError and matching the message."""
    sess = flm.OfflineFlexilims(json_copy)
    with pytest.raises(OSError) as exc_info:
        sess.post(datatype="mouse", name="test_mouse", attributes={})
    assert isinstance(exc_info.value, FlexilimsError)
    assert "already exist in the project " in exc_info.value.args[0]


def test_download_database_deduplicates_types():
    from flexilims.offline import download_database

    class TrackingSession:
        def __init__(self):
            self.queried_types = []
            self.data = {
                "mouse": [
                    {"id": "m1", "type": "mouse", "name": "m1", "origin_id": None}
                ],
                "session": [
                    {"id": "s1", "type": "session", "name": "s1", "origin_id": "m1"}
                ],
            }

        def get(self, datatype, limit=1000, offset=0):
            self.queried_types.append(datatype)
            return self.data.get(datatype, [])[offset : offset + limit]

    sess = TrackingSession()
    db = download_database(sess, types=["mouse", "session", "mouse"], verbose=False)
    assert sess.queried_types == ["mouse", "session"]
    assert list(db.keys()) == ["m1"]
    assert list(db["m1"]["children"].keys()) == ["s1"]


def test_get_handles_missing_and_none_attributes(tmp_path):
    db_file = tmp_path / "null_attrs.json"
    db_file.write_text(
        json.dumps(
            {
                "m1": {"id": "1", "type": "mouse", "name": "m1", "attributes": None},
                "m2": {"id": "2", "type": "mouse", "name": "m2"},
                "m3": {
                    "id": "3",
                    "type": "mouse",
                    "name": "m3",
                    "attributes": {"tag": "hit"},
                },
            }
        )
    )
    sess = flm.OfflineFlexilims(db_file)
    res = sess.get(datatype="mouse", query_key="tag", query_value="hit")
    assert [e["id"] for e in res] == ["3"]

    updated = sess.update_one(id="1", datatype="mouse", attributes={"tag": "added"})
    assert updated["attributes"] == {"tag": "added"}
