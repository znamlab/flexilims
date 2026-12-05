"""Unit tests for the main flexilims wrappers"""

import datetime
import os
from importlib import import_module

import numpy as np
import pytest

try:
    get_password = import_module("flexiznam.config.config_tools").get_password
except ImportError:
    print("Flexiznam is not installed. Will crash at steps requiring passwords")
    get_password = None

import flexilims as flm
from flexilims.utils import FlexilimsError

pytestmark = pytest.mark.integration

TEST_URL = "http://operon.thecrick.test/api/"
# BASE_URL = "https://operon.thecrick.org/api/"
USERNAME = "blota"
if get_password is None:
    password = "NotDefined"
else:
    password = get_password(username=USERNAME, app="flexilims")
PROJECT_ID = "606df1ac08df4d77c72c9aa4"  # <- test_api project
PROJECT_ID2 = "610989f9a651ff0b6237e0f6"  # <- test_api demo project
MOUSE_ID = "6094f7212597df357fa24a8c"
IN_GITHUB_ACTIONS = os.getenv("GITHUB_ACTIONS") == "true"
if IN_GITHUB_ACTIONS or get_password is None:
    pytest.skip(
        "Tests require the Crick network and flexiznam credentials.",
        allow_module_level=True,
    )


def test_token():
    tok = flm.get_token(USERNAME, password, base_url=TEST_URL)
    assert len(tok)


def test_update_token():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    ori_tok = sess.session.headers["Authorization"]
    sess.update_token()
    assert sess.session.headers["Authorization"] != ori_tok


def test_session_creation():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    assert sess.project_id is None
    sess.project_id = PROJECT_ID
    sess = flm.Flexilims(USERNAME, password, project_id=PROJECT_ID, base_url=TEST_URL)
    assert sess.project_id == PROJECT_ID
    old_token = sess.session.headers["Authorization"].split(" ")[1]
    tok = flm.get_token(USERNAME, password, base_url=TEST_URL)
    sess = flm.Flexilims(USERNAME, password, token=tok, base_url=TEST_URL)
    assert sess.session.headers["Authorization"] != old_token
    assert sess.session.headers["Authorization"] == tok["Authorization"]


def test_safe_execute():
    from flexilims.utils import AuthenticationError

    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    rep = sess.safe_execute("json", sess.session.get, sess.base_url + "projects")
    assert len(rep) >= 1
    sess.session.headers["Authorization"] = "Bearer invalid_token"
    with pytest.raises(AuthenticationError) as exc_info:
        rep = sess.session.get(sess.base_url + "projects")
        sess.handle_error(rep)
    assert exc_info.value.args[0] == "Forbidden. Are you logged in?"
    # this does not change the token
    assert sess.session.headers["Authorization"] == "Bearer invalid_token"
    rep = sess.safe_execute("json", sess.session.get, sess.base_url + "projects")
    # this does
    assert sess.session.headers["Authorization"] != "Bearer invalid_token"


def test_unvalid_request():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    sess.update_token()
    rep = sess.session.get(
        sess.base_url + "get",
        params=dict(type="recording", randomstuff="randomtext", project_id=PROJECT_ID),
    )
    assert rep.status_code == 400
    err = flm.main.parse_error(rep.content)
    get_valid_fields = (
        "[type, name, origin_id, custom_entity_id, project_id, attributes, "
        "custom_entities, detach_custom_entities, id, date_created, created_by, "
        "date_created_operator, query_key, query_value, "
        "strict_validation, allow_nulls, external_resource, query_value_data_type, "
        "offset, limit, cross_project_entity]"
    )
    err_msg = " randomstuff is not valid. Valid fields are "
    assert err["message"] == err_msg + get_valid_fields


def test_delete():
    sess = flm.Flexilims(USERNAME, password, project_id=PROJECT_ID, base_url=TEST_URL)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    rep = sess.post(
        datatype="recording",
        name=f"rec_to_delete_{now}",
        origin_id=MOUSE_ID,
        attributes=dict(path="temp"),
        strict_validation=False,
    )
    try:
        assert sess.get(datatype="recording", id=rep["id"])
        dlm = sess.delete(rep["id"])
        assert dlm == "deleted successfully 1"
        assert not sess.get(datatype="recording", id=rep["id"])
        dlm = sess.delete(rep["id"])
        assert dlm == "deleted successfully 0"
    finally:
        try:
            sess.delete(rep["id"])
        except OSError:
            pass


def test_delete_by_origin_name():
    sess = flm.Flexilims(USERNAME, password, project_id=PROJECT_ID, base_url=TEST_URL)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        parent = sess.post(
            datatype="session",
            name=f"del_origin_sess_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="temp"),
            strict_validation=False,
        )
        created_ids.append(parent["id"])
        rec1 = sess.post(
            datatype="recording",
            name=f"del_origin_rec1_{now}",
            origin_id=parent["id"],
            attributes=dict(path="temp"),
            strict_validation=False,
        )
        created_ids.append(rec1["id"])
        rec2 = sess.post(
            datatype="recording",
            name=f"del_origin_rec2_{now}",
            origin_id=parent["id"],
            attributes=dict(path="temp"),
            strict_validation=False,
        )
        created_ids.append(rec2["id"])
        grandchild = sess.post(
            datatype="dataset",
            name=f"del_origin_ds_{now}",
            origin_id=rec1["id"],
            attributes=dict(path="temp", dataset_type="camera"),
            strict_validation=False,
        )
        created_ids.append(grandchild["id"])

        dlm = sess.delete(datatype="recording", origin_name=parent["name"])
        assert dlm == "deleted successfully 2"
        assert not sess.get(datatype="recording", id=rec1["id"])
        assert not sess.get(datatype="recording", id=rec2["id"])
        assert sess.get(datatype="session", id=parent["id"])
        # Deleting by (datatype, origin_name) is not recursive: grandchild survives
        assert sess.get(datatype="dataset", id=grandchild["id"])
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_get_req():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        temp_sess = sess.post(
            datatype="session",
            name=f"test_get_sess_{now}",
            project_id=PROJECT_ID,
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session"),
            strict_validation=False,
        )
        created_ids.append(temp_sess["id"])
        temp_rec = sess.post(
            datatype="recording",
            name=f"test_get_rec_{now}",
            project_id=PROJECT_ID,
            origin_id=temp_sess["id"],
            attributes=dict(
                path="test/session/recording", rec_attr="attribute of recording"
            ),
            strict_validation=False,
        )
        created_ids.append(temp_rec["id"])
        temp_ds = sess.post(
            datatype="dataset",
            name=f"test_get_ds_{now}",
            project_id=PROJECT_ID,
            origin_id=temp_rec["id"],
            attributes=dict(
                path="test/session/recording",
                dataset_type="test_dataset",
                ds_attr="attribute of dataset",
            ),
            strict_validation=False,
        )
        created_ids.append(temp_ds["id"])

        # basic test
        assert len(sess.get(datatype="session", project_id=PROJECT_ID)) >= 1
        r = sess.get(datatype="recording", project_id=PROJECT_ID)
        assert len(r) >= 1
        # test all filtering arguments:
        r = sess.get(
            datatype="recording",
            project_id=PROJECT_ID,
            query_key="rec_attr",
            query_value="attribute of recording",
        )
        assert any(el["id"] == temp_rec["id"] for el in r)
        r = sess.get(datatype="dataset", project_id=PROJECT_ID, id=MOUSE_ID)
        assert len(r) == 0
        r = sess.get(datatype="dataset", project_id=PROJECT_ID, name="MOUSE_ID")
        assert len(r) == 0
        r = sess.get(datatype="mouse", project_id=PROJECT_ID, id=MOUSE_ID)
        assert len(r) == 1
        r = sess.get(
            datatype="dataset", project_id=PROJECT_ID, created_by=temp_ds["createdBy"]
        )
        assert any(el["id"] == temp_ds["id"] for el in r)
        cutoff = temp_ds["dateCreated"]
        r = sess.get(
            datatype="dataset",
            project_id=PROJECT_ID,
            date_created=cutoff,
            date_created_operator="gt",
        )
        r2 = sess.get(datatype="dataset", project_id=PROJECT_ID, date_created=cutoff)
        assert (len(r) == len(r2)) and all([el in r2 for el in r])
        assert all(el["dateCreated"] >= cutoff for el in r)
        assert any(el["id"] == temp_ds["id"] for el in r)
        r = sess.get(
            datatype="dataset",
            project_id=PROJECT_ID,
            date_created=cutoff,
            date_created_operator="lt",
        )
        assert all(el["dateCreated"] <= cutoff for el in r)
        assert any(el["id"] == temp_ds["id"] for el in r)
        r = sess.get(datatype="dataset", project_id=PROJECT_ID, name=temp_ds["name"])
        assert (len(r) == 1) and (r[0]["name"] == temp_ds["name"])
        # test getting by name with no datatype
        r = sess.get(project_id=PROJECT_ID, name=temp_ds["name"])
        assert (len(r) == 1) and (r[0]["name"] == temp_ds["name"])
        # It works even without the project_id or datatype
        r = sess.get(datatype="dataset", name=temp_ds["name"])
        assert (len(r) == 1) and (r[0]["name"] == temp_ds["name"])
        r = sess.get(name=temp_ds["name"])
        assert (len(r) == 1) and (r[0]["name"] == temp_ds["name"])
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_get_error():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    with pytest.raises(OSError) as exc_info:
        sess.get(datatype="InvalidType", project_id=PROJECT_ID)
    assert (
        exc_info.value.args[0]
        == "Error 400:  type &#39;InvalidType&#39; is not defined"
    )
    with pytest.raises(OSError) as exc_info:
        sess.get(datatype="session", project_id="NotAProject")
    assert (
        exc_info.value.args[0] == "Error 400:  project_id not valid, please provide "
        "a valid hexadecimal value"
    )
    with pytest.raises(OSError) as exc_info:
        sess.get(datatype="session", project_id=PROJECT_ID, id="invalid")
    assert (
        exc_info.value.args[0] == "Error 400:  please provide a valid hexadecimal "
        "value for id"
    )


def test_get_children():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        temp_sess = sess.post(
            datatype="session",
            name=f"test_ch_sess_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session"),
            strict_validation=False,
        )
        created_ids.append(temp_sess["id"])
        temp_rec = sess.post(
            datatype="recording",
            name=f"test_ch_rec_{now}",
            origin_id=temp_sess["id"],
            attributes=dict(
                path="test/session/recording", rec_attr="attribute of recording"
            ),
            strict_validation=False,
        )
        created_ids.append(temp_rec["id"])
        temp_ds = sess.post(
            datatype="dataset",
            name=f"test_ch_ds_{now}",
            origin_id=temp_rec["id"],
            attributes=dict(path="test/session/recording", dataset_type="test_dataset"),
            strict_validation=False,
        )
        created_ids.append(temp_ds["id"])

        mouse_ch = sess.get_children(id=MOUSE_ID)
        assert temp_sess["name"] in [c["name"] for c in mouse_ch]
        sess_ch = sess.get_children(id=temp_sess["id"])
        assert [c["name"] for c in sess_ch] == [temp_rec["name"]]
        rec_ch = sess.get_children(id=temp_rec["id"])
        assert [c["name"] for c in rec_ch] == [temp_ds["name"]]
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_get_children_error():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    with pytest.raises(OSError) as exc_info:
        sess.get_children(id="unvalid_id")
    assert (
        exc_info.value.args[0] == "Error 400:  id not valid, please provide a "
        "hexadecimal value"
    )


def test_get_project_info():
    sess = flm.Flexilims(USERNAME, password=password, base_url=TEST_URL)
    pj = sess.get_project_info()
    assert isinstance(pj, list)
    assert len(pj) > 1
    assert all(["uuid" in p for p in pj])


def test_update_one_errors():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        rec1 = sess.post(
            datatype="recording",
            name=f"test_u1e_rec1_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="test/rec1"),
            strict_validation=False,
        )
        created_ids.append(rec1["id"])
        rec2 = sess.post(
            datatype="recording",
            name=f"test_u1e_rec2_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="test/rec2"),
            strict_validation=False,
        )
        created_ids.append(rec2["id"])

        with pytest.raises(OSError) as exc_info:
            sess.update_one(
                id=MOUSE_ID, datatype="mouse", attributes=dict(camel="humpy")
            )
        assert exc_info.value.args[0] == (
            "Error 400:  Update failed. &#39;note&#39; is not "
            "defined in lab settings. If you have "
            "&#39;null&#39; values please substitute (null) "
            "with empty string (&#39;&#39;) "
        )
        # Even without strict validation, invalid enum values fail
        with pytest.raises(OSError) as exc_info:
            sess.update_one(
                id=rec1["id"],
                datatype="recording",
                attributes=dict(recording_type="humpy"),
                strict_validation=False,
            )
        assert exc_info.value.args[0] == (
            "Error 400:  Update failed. &#39;humpy&#39; is not"
            " a valid value for recording_type. If you have"
            " &#39;null&#39; values please substitute (null)"
            " with empty string (&#39;&#39;) "
        )
        with pytest.raises(OSError) as exc_info:
            sess.update_one(
                id=rec2["id"],
                name=rec1["name"],
                datatype="recording",
                strict_validation=False,
            )
        assert exc_info.value.args[0] == (
            "Error 400:  Update failed. Check sample name. "
            f"Sample {rec1['name']} already exist in the "
            "project test. If you have &#39;null&#39; values "
            "please substitute (null) with empty string ("
            "&#39;&#39;) "
        )
        with pytest.raises(OSError) as exc_info:
            sess.update_one(
                id=rec1["id"],
                origin_id="randomness",
                datatype="recording",
                strict_validation=False,
            )
        assert exc_info.value.args[0] == (
            "Error 400:  please provide a valid hexadecimal value for origin_id"
        )
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_update_one():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        temp_sess = sess.post(
            datatype="session",
            name=f"test_u1_sess_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session"),
            strict_validation=False,
        )
        created_ids.append(temp_sess["id"])
        original = sess.post(
            datatype="recording",
            name=f"test_u1_rec_{now}",
            origin_id=temp_sess["id"],
            attributes=dict(path="test/session/recording", rec_attr="val"),
            strict_validation=False,
        )
        created_ids.append(original["id"])

        orid = original["origin_id"]
        entity_id = original["id"]
        # update nothing
        rep = sess.update_one(
            id=entity_id, datatype="recording", strict_validation=False
        )
        orig_cmp = dict(original)
        orig_cmp.pop("dateUpdated", None)
        rep_cmp = dict(rep)
        rep_cmp.pop("dateUpdated", None)
        rep_cmp.pop("objects", None)
        orig_cmp.pop("objects", None)
        assert rep_cmp == orig_cmp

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
            allow_nulls=True,
            attributes=dict(
                nested=dict(level="new_test", empty=""),
                list=["a", 1],
                number=12,
                nan="NaN",
                empty_attr="",
            ),
        )
        assert isinstance(rep["attributes"]["nested"], dict)
        assert rep["attributes"]["nested"]["level"] == "new_test"
        assert rep["attributes"]["nan"] == "NaN"
        assert rep["attributes"]["nested"]["empty"] == ""
        assert rep["attributes"]["empty_attr"] is None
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

        # when allow_nulls is False, '' is ignored while explicit None is stored
        # natively. Operon returns 500 when allow_nulls=False combines "" with
        # non-empty str values, so test non-empty str updates separately from "".
        rep = sess.update_one(
            id=entity_id,
            datatype="recording",
            strict_validation=False,
            allow_nulls=False,
            attributes=dict(
                test_unique=21,
                nan="non_empty",
                explicit_none=None,
                CamelCase="CamelCase",
            ),
        )
        assert rep["attributes"]["test_unique"] == 21
        assert rep["attributes"]["nan"] == "non_empty"
        assert rep["attributes"]["explicit_none"] is None
        rep = sess.update_one(
            id=entity_id,
            datatype="recording",
            strict_validation=False,
            allow_nulls=False,
            attributes=dict(test_unique=22, empty_ignored=""),
        )
        assert rep["attributes"]["test_unique"] == 22
        assert "empty_ignored" not in rep["attributes"]
        rep = sess.update_one(
            id=entity_id,
            datatype="recording",
            strict_validation=False,
            allow_nulls=False,
            attributes=dict(nan=""),
        )
        assert rep["attributes"]["nan"] == "non_empty"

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
        renamed = f"R101501_new_name_{now}"
        rep = sess.update_one(
            id=entity_id,
            name=renamed,
            datatype="recording",
            strict_validation=False,
        )
        assert rep["name"] == renamed
        sess.update_one(
            id=entity_id,
            name=original["name"],
            datatype="recording",
            strict_validation=False,
        )

        # update origin_id only
        rep = sess.update_one(
            id=entity_id,
            origin_id=MOUSE_ID,
            datatype="recording",
            strict_validation=False,
        )
        assert rep["origin_id"] == MOUSE_ID
        # put back original id
        rep = sess.update_one(
            id=entity_id, origin_id=orid, datatype="recording", strict_validation=False
        )
        assert rep["origin_id"] == orid

        datatypes = dict(
            dataset_type="camera",
            path="random",
            int=12,
            float=12.1,
            list=[0, 1],
            tuple=(0, 1),
            dict=dict(o=2),
            bool_t=True,
            bool_f=False,
            empty_dict=dict(),
            empty_list=[],
            empty_str="",
        )
        rep = sess.update_one(
            id=entity_id,
            datatype="recording",
            strict_validation=False,
            allow_nulls=True,
            attributes=datatypes,
        )

        gt = sess.get(datatype="recording", id=entity_id)[0]["attributes"]
        transformed = dict(tuple=[], empty_str=None)  # "" -> None, unlike POST
        for k in datatypes:
            if k in transformed:
                expected = type(transformed[k])
            else:
                expected = type(datatypes[k])
            assert isinstance(gt[k], expected)
        assert gt["empty_dict"] == {}
        assert gt["empty_list"] == []
        assert gt["empty_str"] is None
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_update_many_req():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    uniq_val = f"unique_{now}"
    created_ids = []
    try:
        temp_sess = sess.post(
            datatype="session",
            name=f"test_um_sess_{now}",
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session", test_uniq=uniq_val),
            strict_validation=False,
        )
        created_ids.append(temp_sess["id"])

        rep = sess.update_many(
            datatype="session",
            update_key="test_attribute",
            update_value="new_value",
            query_key="test_uniq",
            query_value="nonexistingvalue",
        )
        assert (
            rep == "updated successfully 0 items of type session with"
            " test_attribute=new_value"
        )
        rep = sess.update_many(
            datatype="session",
            query_key="test_uniq",
            query_value=uniq_val,
            update_key="test_uniq",
            update_value=uniq_val,
        )
        assert (
            rep
            == f"updated successfully 1 items of type session with test_uniq={uniq_val}"
        )
        rep = sess.update_many(
            datatype="dataset",
            query_key="path",
            query_value="unique/fake/path",
            update_key="is_raw",
            update_value="yes",
        )
        assert rep == "updated successfully 0 items of type dataset with is_raw=yes"
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_post_req():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    ids = []
    try:
        rep = sess.post(
            datatype="session",
            name="test_ran_on_%s" % now,
            origin_id=MOUSE_ID,
            attributes=dict(path="test/session"),
        )
        assert rep["attributes"]["path"] == "test/session"
        ids.append((rep["id"], rep["type"]))
        attributes = dict(
            session=rep["id"],
            trial=1,
            CamelCase="CamelCase",
            path="test/session/recording",
        )
        rep = sess.post(
            datatype="recording",
            name="test_ran_on_%s_with_origin2" % now,
            attributes=attributes,
            origin_id=MOUSE_ID,
            strict_validation=False,
        )
        ids.append((rep["id"], rep["type"]))
        assert rep["attributes"] != attributes
        lower_case = {k.lower(): v for k, v in attributes.items()}
        assert rep["attributes"] == lower_case

        datatypes = dict(
            dataset_type="camera",
            path="random",
            int=12,
            float=12.1,
            list=[0, 1],
            tuple=(0, 1),
            dict=dict(o=2),
            bool_t=True,
            bool_f=False,
            empty_dict=dict(),
            empty_list=[],
            empty_str="",
        )
        rep = sess.post(
            datatype="dataset",
            name="test_ran_on_%s_dataset" % now,
            attributes=datatypes,
            origin_id=rep["id"],
            strict_validation=False,
        )
        ids.append((rep["id"], rep["type"]))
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
        assert gt["empty_dict"] == {}
        assert gt["empty_list"] == []
        assert gt["empty_str"] == ""
    finally:
        for i, dtype in reversed(ids):
            try:
                sess.delete(i)
            except OSError:
                pass
            assert not sess.get(datatype=dtype, id=i)


def test_post_null():
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    created_ids = []
    try:
        rep = sess.post(
            datatype="session",
            name="test_ran_on_%s" % now,
            attributes=dict(
                path="none",
                empty="",
                none=None,
                nan=float("nan"),
                null_str="null",
                nested={"none": None, "empty_dict": {}, "empty_list": []},
            ),
            origin_id=MOUSE_ID,
            strict_validation=False,
        )
        created_ids.append(rep["id"])
        for attrs in (
            rep["attributes"],
            sess.get(datatype="session", id=rep["id"])[0]["attributes"],
        ):
            assert attrs["empty"] == ""
            assert attrs["none"] is None
            assert attrs["nan"] is None
            assert attrs["null_str"] == "null"
            assert attrs["nested"] == {"none": None, "empty_dict": {}, "empty_list": []}

        # Operon /get omits entities that have an attribute literally keyed "null",
        # though POST and /get-children return it intact.
        rep_null_key = sess.post(
            datatype="session",
            name="test_null_key_%s" % now,
            attributes=dict(path="none", null="null"),
            origin_id=MOUSE_ID,
            strict_validation=False,
        )
        created_ids.append(rep_null_key["id"])
        assert rep_null_key["attributes"]["null"] == "null"
        children = [
            c for c in sess.get_children(MOUSE_ID) if c["id"] == rep_null_key["id"]
        ]
        assert len(children) == 1
        assert children[0]["attributes"]["null"] == "null"

        for bad_float in (float("inf"), float("-inf")):
            with pytest.raises(FlexilimsError):
                sess.post(
                    datatype="session",
                    name=f"test_inf_{now}",
                    attributes=dict(path="none", bad=bad_float),
                    origin_id=MOUSE_ID,
                    strict_validation=False,
                )
            with pytest.raises(FlexilimsError):
                sess.update_one(
                    id=rep["id"],
                    datatype="session",
                    attributes=dict(bad=[bad_float]),
                    strict_validation=False,
                )
    finally:
        for ent_id in reversed(created_ids):
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_operon_stores_raw_non_finite_as_strings():
    """Document why `flexilims` must reject `inf` client-side.

    `requests` refuses to encode NaN/inf, but Operon itself accepts the non-standard
    JSON tokens `Infinity`, `-Infinity`, and `NaN` on both `/save` and
    `/update-one` and silently stores them as *strings* (at all levels). Only
    overflowing literals such as `1e400` are rejected ("JSON not valid").
    """
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    headers = {"Content-Type": "application/json"}
    raw_attrs = (
        '{"path": "none", "inf": Infinity, "neginf": -Infinity, "nan": NaN,'
        ' "nested": {"x": Infinity}, "list": [1, Infinity]}'
    )
    expected = {
        "path": "none",
        "inf": "Infinity",
        "neginf": "-Infinity",
        "nan": "NaN",
        "nested": {"x": "Infinity"},
        "list": [1, "Infinity"],
    }
    created_ids = []
    try:
        body = (
            '{"type": "session", "name": "test_raw_inf_%s", "project_id": "%s",'
            ' "origin_id": "%s", "attributes": %s}'
            % (now, PROJECT_ID, MOUSE_ID, raw_attrs)
        )
        r = sess.session.post(TEST_URL + "save", data=body, headers=headers)
        assert r.status_code == 200
        ent_id = r.json()["id"]
        created_ids.append(ent_id)
        assert r.json()["attributes"] == expected
        assert sess.get(datatype="session", id=ent_id)[0]["attributes"] == expected

        r = sess.session.put(
            TEST_URL + "update-one",
            params=dict(type="session", id=ent_id),
            data='{"attributes": {"upd": Infinity}}',
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["attributes"]["upd"] == "Infinity"

        r = sess.session.post(
            TEST_URL + "save",
            data=body.replace("test_raw_inf_", "test_raw_overflow_").replace(
                "Infinity}", "1e400}", 1
            ),
            headers=headers,
        )
        assert r.status_code == 400
    finally:
        for ent_id in created_ids:
            try:
                sess.delete(ent_id)
            except OSError:
                pass


def test_post_error():
    sess = flm.Flexilims(USERNAME, password, base_url=TEST_URL)
    with pytest.raises(IOError):
        sess.post(
            datatype="recording",
            name="randomname",
            project_id=PROJECT_ID,
            attributes=dict(random_attribute="should fail"),
        )

    with pytest.raises(AssertionError):
        sess.post(datatype="mouse", project_id=None, name="temp", attributes={})
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="NotAType", project_id=PROJECT_ID, name="temp", attributes={}
        )
    assert exc_info.value.args[0] == "Error 400:  type provided is not defined"
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="mouse", project_id="InvalidProject", name="temp", attributes={}
        )
    assert exc_info.value.args[0] == (
        "Error 400:  please provide a valid hexadecimal value for project_id"
    )
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="recording",
            project_id=PROJECT_ID,
            name="test_ran_on_%s_with_origin" % "now",
            attributes=dict(rec=10),
            origin_id="605a36c53b38df2abd7757e9",
        )
    assert exc_info.value.args[0] == "Error 400:  origin not found"
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="recording",
            project_id=PROJECT_ID,
            name="test_ran_on_%s_with_origin" % "now",
            attributes=dict(rec=10),
            origin_id=MOUSE_ID,
        )
    err_msg = (
        "Error 400:  Save failed. &#39;rec&#39; is not defined in lab settings. "
        "If you have &#39;null&#39; values please substitute (null) with empty "
        "string (&#39;&#39;) "
    )
    assert exc_info.value.args[0] == err_msg
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="dataset", project_id=PROJECT_ID, name="suite2p", attributes=dict()
        )
    err_msg = (
        "Error 400:  Save failed. &#39;path&#39; is a necessary attribute for "
        "dataset. If you have &#39;null&#39; values please substitute (null) "
        "with empty string (&#39;&#39;) "
    )
    assert exc_info.value.args[0] == err_msg
    with pytest.raises(OSError) as exc_info:
        sess.post(
            datatype="dataset",
            project_id=PROJECT_ID,
            name="suite2prandom",
            attributes=dict(datatype="camOra"),
        )
    err_msg = (
        "Error 400:  Save failed. &#39;datatype&#39; is not defined in lab "
        "settings. If you have &#39;null&#39; values please substitute (null) "
        "with empty string (&#39;&#39;) "
    )
    assert exc_info.value.args[0] == err_msg
    json_error = dict(
        set={1, 2},
        complex=complex(1, 1),
        frozenset=frozenset({1}),
        bytes=bytes(0),
        array=np.arange(10),
    )
    for k, v in json_error.items():
        with pytest.raises(TypeError):
            sess.post(
                datatype="dataset",
                project_id=PROJECT_ID,
                name="random",
                attributes=dict(k=v, path="p"),
            )

    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    for bad_attr in ("a.b", ".", "$bad"):
        with pytest.raises(FlexilimsError):
            sess.post(
                datatype="session",
                name="test_ran_on_%s" % now,
                attributes={bad_attr: "fine+value", "path": "o"},
                project_id=PROJECT_ID,
                strict_validation=False,
            )

    # Non-BSON-restricted characters (previously blocked by SPECIAL_CHARACTERS)
    # are accepted by the server when strict_validation=False.
    rep = sess.post(
        datatype="session",
        name="test_special_keys_%s" % now,
        attributes={"plu+s": "ok", "I can't": "ok", "path": "o"},
        project_id=PROJECT_ID,
        strict_validation=False,
    )
    try:
        fetched = sess.get(datatype="session", id=rep["id"])[0]
        assert fetched["attributes"]["plu+s"] == "ok"
        assert fetched["attributes"]["i can't"] == "ok"
    finally:
        sess.delete(rep["id"])


def test_bool_attribute():
    """Adding and updating boolean False had some issues"""
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    rep = sess.post(
        datatype="session",
        name="test_ran_on_%s" % now,
        attributes=dict(
            boolean_false=False,
            boolean_true=True,
            int_0=0,
            int_1=1,
            float_0=0.0,
            float_1=1.0,
            str_False="False",
            str_True="True",
            path="test/session",
        ),
        strict_validation=False,
    )
    try:
        assert rep["attributes"]["boolean_false"] == False  # noqa: E712
        assert rep["attributes"]["boolean_true"] == True  # noqa: E712
        assert rep["attributes"]["int_0"] == 0  # noqa: E712
        assert rep["attributes"]["int_1"] == 1  # noqa: E712
        # For some reason the attributes are now lowercase
        assert rep["attributes"]["str_false"] == "False"  # noqa: E712
        assert rep["attributes"]["str_true"] == "True"  # noqa: E712
        test = sess.get(datatype="session", id=rep["id"])[0]
        assert test["attributes"]["boolean_false"] == False  # noqa: E712
        assert test["attributes"]["boolean_true"] == True  # noqa: E712
        assert test["attributes"]["int_0"] == 0  # noqa: E712
        assert test["attributes"]["int_1"] == 1  # noqa: E712
        assert test["attributes"]["str_false"] == "False"  # noqa: E712
        assert test["attributes"]["str_true"] == "True"  # noqa: E712

        rep["attributes"]["str_False"] = False
        rep["attributes"]["str_True"] = True
        rep["attributes"].pop("str_false")
        rep["attributes"].pop("str_true")
        rep2 = sess.update_one(
            id=rep["id"],
            datatype="session",
            attributes=rep["attributes"],
            strict_validation=False,
        )
        assert rep2["attributes"]["str_False"] == False  # noqa: E712
        assert rep2["attributes"]["str_True"] == True  # noqa: E712
        assert rep2["attributes"]["int_0"] == 0  # noqa: E712
        assert rep2["attributes"]["int_1"] == 1  # noqa: E712
        assert rep2["attributes"]["boolean_false"] == False  # noqa: E712
        assert rep2["attributes"]["boolean_true"] == True  # noqa: E712
        # keep everything as boolean now
        rep3 = sess.update_one(
            id=rep["id"],
            datatype="session",
            attributes=dict(
                boolean_false=False,
                boolean_true=True,
                str_False=False,
                str_True=True,
                int_0=False,
                int_1=True,
                float_0=False,
                float_1=True,
            ),
            strict_validation=False,
        )
        assert rep3["attributes"]["str_False"] == False  # noqa: E712
        assert rep3["attributes"]["str_True"] == True  # noqa: E712
        assert rep3["attributes"]["int_0"] == False  # noqa: E712
        assert rep3["attributes"]["int_1"] == True  # noqa: E712
        assert rep3["attributes"]["float_0"] == False  # noqa: E712
        assert rep3["attributes"]["float_1"] == True  # noqa: E712
    finally:
        try:
            sess.delete(rep["id"])
        except OSError:
            pass


def test_case_insensitive():
    """It's unclear when flexilims allows to upload case sensitive attributes"""
    # Post will lower case everything:
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    rep = sess.post(
        datatype="session",
        name="test_ran_on_%s" % now,
        attributes=dict(CamelCase="CamelCase", Up="Up", up="up", path="test/session"),
        strict_validation=False,
    )
    try:
        assert rep["attributes"]["camelcase"] == "CamelCase"  # noqa: E712
        assert rep["attributes"]["up"] == "up"  # noqa: E712
        assert "Up" not in rep["attributes"]  # noqa: E712
        getitback = sess.get(datatype="session", id=rep["id"])[0]

        assert getitback["attributes"]["camelcase"] == "CamelCase"  # noqa: E712
        assert getitback["attributes"]["up"] == "up"  # noqa: E712
        assert "Up" not in getitback["attributes"]  # noqa: E712

        # Update will not lower case existing attributes:
        attributes = {}
        attributes["Up"] = "Up"
        attributes["up"] = "up"
        attributes["CamelCase"] = "CamelCase"
        attributes["NewAttr"] = "NewAttr"
        rep2 = sess.update_one(
            id=rep["id"],
            datatype="session",
            attributes=attributes,
            strict_validation=False,
        )
        assert "CamelCase" in rep2["attributes"]  # noqa: E712
        assert "camelcase" in rep2["attributes"]  # noqa: E712
        assert "up" in rep2["attributes"]  # noqa: E712
        assert "Up" in rep2["attributes"]  # noqa: E712
        assert "NewAttr" in rep2["attributes"]  # noqa: E712
    finally:
        try:
            sess.delete(rep["id"])
        except OSError:
            pass


def test_multiproject():
    # Test that entity with same name across project can be retrieved
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    name = f"test_multiproject_{now}"
    sess = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID, password=password, base_url=TEST_URL
    )
    sess2 = flm.Flexilims(
        USERNAME, project_id=PROJECT_ID2, password=password, base_url=TEST_URL
    )
    created = []
    try:
        ent_one = sess.post(
            datatype="session",
            name=name,
            attributes=dict(path="temp", note="first"),
            strict_validation=False,
        )
        created.append((sess, ent_one["id"]))
        ent_two = sess2.post(
            datatype="session",
            name=name,
            attributes=dict(path="temp", note="second"),
            strict_validation=False,
        )
        created.append((sess2, ent_two["id"]))
        assert ent_one["id"] != ent_two["id"]
        assert sess.get(datatype="session", name=name)[0]["id"] == ent_one["id"]
        assert (
            sess.get(datatype="session", name=name, project_id=PROJECT_ID2)[0]["id"]
            == ent_two["id"]
        )
    finally:
        for s, ent_id in reversed(created):
            try:
                s.delete(ent_id)
            except OSError:
                pass


if __name__ == "__main__":
    test_get_req()
    test_update_many_req()
    test_delete()
    test_update_one()
    test_multiproject()
    test_token()
    test_update_token()
    test_session_creation()
    test_safe_execute()
    test_unvalid_request()

    test_get_error()
    test_get_children()
    test_get_children_error()
    test_get_project_info()
    test_update_one_errors()
    test_post_req()
    test_post_null()
    test_post_error()
