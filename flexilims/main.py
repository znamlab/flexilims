"""Generic function to interface with flexilims"""

import re
import time
import warnings

import requests
from requests.auth import HTTPBasicAuth

from flexilims.utils import (
    AuthenticationError,
    FlexilimsError,
    check_flexilims_validity,
)

BASE_URL = "https://operon.thecrick.org/api/"
# Or test API
# BASE_URL = "http://operon.thecrick.test/api/"
DEFAULT_TIMEOUT = 60


class Flexilims(object):
    """Main class to interface with flexilims

    Args:
        username: username to connect to flexilims
        password: password to connect to flexilims
        project_id: hexadecimal id of the project to use
        base_url: base url of the flexilims server
        token: if you already have a token, you can pass it here
        timeout: default request timeout in seconds (default: 60)
    """

    def __init__(
        self,
        username,
        password,
        project_id=None,
        base_url=BASE_URL,
        token=None,
        timeout=DEFAULT_TIMEOUT,
    ):
        assert isinstance(base_url, str), "base_url must be a string"
        assert base_url.endswith("api/"), "base_url must end with 'api/'"

        self.username = username
        self.password = password
        self.base_url = base_url
        self.project_id = project_id
        self.timeout = timeout
        self.log = []
        self.session = self.create_session(password, token=token)

    def create_session(self, password, token=None):
        """Create a session with authentication information"""
        if hasattr(self, "session"):
            print("Session already exists.")
            return self.session

        session = requests.Session()
        if token is None:
            token = get_token(
                self.username, password, self.base_url, timeout=self.timeout
            )

        session.headers.update(token)
        self.log.append("Session created for user %s" % self.username)
        return session

    def update_token(self, timeout=600):
        """Update the token in the session"""
        token = None
        deadline = time.monotonic() + timeout
        while token is None and time.monotonic() < deadline:
            try:
                token = get_token(
                    self.username, self.password, self.base_url, timeout=self.timeout
                )
            except (IOError, requests.exceptions.RequestException):
                if time.monotonic() >= deadline:
                    break
                print("Failed to get a token. Retrying in 5 seconds.")
                time.sleep(min(5, max(0, deadline - time.monotonic())))
        if token is None:
            raise IOError("Failed to get a token. Timeout reached.")
        self.session.headers.update(token)

    def get(
        self,
        datatype=None,
        project_id=None,
        query_key=None,
        query_value=None,
        created_by=None,
        id=None,
        name=None,
        origin_id=None,
        date_created=None,
        date_created_operator=None,
        cross_project_entity=False,
        limit=None,
        offset=None,
    ):
        """Get all the entries of type datatype in the current project

        Args:
            datatype: flexilims type of the object(s)
            project_id: hexadecimal id of the project. If None, will use the session
                default
            id: flexilims id of the object.
            name: name of the object. Note that on the server, if `name` is provided,
                all other query parameters are ignored.
            query_key: attribute name (or sequence of attribute names) to filter the
                results. Multiple attributes are combined with AND.
            query_value: valid value (or sequence of values, in the same order as
                `query_key`) for `query_key`.
            origin_id: hexadecimal id of the origin of the object
            created_by: name of the user who created the object
            date_created: cutoff date. Only elements with date creation greater
                (default) or lower than this date will be return (see
                date_created_operator), in unix time since epoch.
            date_created_operator: 'gt' or 'lt' for greater or lower than (default to
                'gt') both include exact match
            cross_project_entity (bool): whether to include cross project entity in the
                results (default to False)
            limit (int): maximum number of results to return. If None, omitted from the
                request (server defaults to 1000, which is also the max per call).
            offset (int): 0-based number of results to skip for pagination (default to
                None).
        Returns:
            a list of dictionary with one element per valid flexilimns entry.
        """

        if project_id is None:
            project_id = self.project_id
        params = dict(type=datatype, project_id=project_id)
        if date_created_operator is not None:
            assert date_created_operator in ("gt", "lt")
        elif date_created is not None:
            date_created_operator = "gt"
        if cross_project_entity:
            params["cross_project_entity"] = "yes"
        else:
            params["cross_project_entity"] = "no"
        # add all non-None arguments in the list
        args = (
            "query_key",
            "query_value",
            "id",
            "name",
            "origin_id",
            "date_created",
            "date_created_operator",
            "created_by",
            "limit",
            "offset",
        )
        for arg_name in args:
            if locals()[arg_name] is not None:
                params[arg_name] = locals()[arg_name]

        return self.safe_execute(
            "json", self.session.get, self.base_url + "get", params=params
        )

    def get_children(self, id):
        """Get the children of one entry based on its hexadecimal id

        Args:
            id: hexadecimal id of the parent object
        """
        return self.safe_execute(
            "json", self.session.get, self.base_url + "get-children", params=dict(id=id)
        )

    def get_project_info(self):
        """Get the list of existing project and their properties

        Returns:
            proj_list (list of dict): a list with one dictionary per project
        """
        return self.safe_execute("json", self.session.get, self.base_url + "projects")

    def update_one(
        self,
        id,
        datatype,
        origin_id=None,
        name=None,
        attributes=None,
        strict_validation=True,
        allow_nulls=True,
        project_id=None,
    ):
        """Update one existing entity

        Args:
            id: hexadecimal id of the entity to update on flexilims
            datatype: entity type on flexilims, used to find the entity to update
            origin_id: (optional) new hexadecimal id of the origin for this entity
            name: (optional) new name for this entity. Must be unique
            attributes: (optional) dictionary of attributes to update the entity
            strict_validation: (True by default) if True, check that all attributes are
                               defined in the lab settings
            allow_nulls: (True by default) if True, a top-level attribute set to "" will
                         be set to null (None); if False, top-level "" values will be
                         ignored and not updated. Explicit None always sets the
                         attribute to null (None) natively on Operon.
                         Note that required attributes cannot be set to None.
            project_id: deprecated and ignored (`PUT /update-one` does not accept
                `project_id`).

        Returns: reply from flexilims
        """
        if project_id is not None:
            warnings.warn(
                "`project_id` is deprecated in `update_one` and ignored by the server.",
                DeprecationWarning,
                stacklevel=2,
            )

        params = dict(type=datatype, id=id)
        json_data = {}
        if name is not None:
            json_data["name"] = name
        if origin_id is not None:
            json_data["origin_id"] = origin_id
        if attributes is not None:
            json_data["attributes"] = check_flexilims_validity(attributes)

        address = "update-one"
        # add flags
        if strict_validation:
            params["strict_validation"] = "true"
        if allow_nulls:
            params["allow_nulls"] = "true"
        return self.safe_execute(
            "json",
            self.session.put,
            self.base_url + address,
            params=params,
            json=json_data,
        )

    def update_many(
        self,
        datatype,
        update_key,
        update_value,
        query_key=None,
        query_value=None,
        project_id=None,
        strict_validation=False,
        allow_non_str=False,
    ):
        """Update many existing entity

        Args:
            datatype: entity type on flexilims, used to find the entity to update
            update_key: attribute that you want to update
            update_value: new value for the attributes (must be a str unless
                `allow_non_str=True`, as the `update-many` endpoint only stores strings)
            query_key (optional): attribute to select which entries to update
            query_value (optional): valid value for query_key
            project_id (optional): hexadecimal project id. Use self.project if None.
            strict_validation: (False by default) if True, check that all attributes
                               are defined in the lab settings (note: not listed in the
                               current `update-many` API docs)
            allow_non_str: (False by default) if False, raise `TypeError` if any
                provided argument is not a `str`. Set to True to bypass this check.

        Returns: reply from flexilims
        """

        if project_id is None:
            project_id = self.project_id
        if not allow_non_str:
            if not isinstance(update_value, str):
                raise TypeError(
                    "`update_value` must be a str in `update_many` "
                    f"(got {type(update_value).__name__}). The `update-many` endpoint "
                    "only stores string values; pass `allow_non_str=True` to bypass "
                    "this check."
                )
            if query_value is not None and not isinstance(query_value, str):
                raise TypeError(
                    "`query_value` must be a str in `update_many` "
                    f"(got {type(query_value).__name__}). The `update-many` endpoint "
                    "only matches string-typed attributes; pass `allow_non_str=True` "
                    "to bypass this check."
                )
            for arg_name, arg_val in (
                ("datatype", datatype),
                ("update_key", update_key),
            ):
                if not isinstance(arg_val, str):
                    raise TypeError(
                        f"`{arg_name}` must be a str in `update_many` "
                        f"(got {type(arg_val).__name__}); pass `allow_non_str=True` "
                        "to bypass this check."
                    )
            for arg_name, arg_val in (
                ("query_key", query_key),
                ("project_id", project_id),
            ):
                if arg_val is not None and not isinstance(arg_val, str):
                    raise TypeError(
                        f"`{arg_name}` must be a str in `update_many` "
                        f"(got {type(arg_val).__name__}); pass `allow_non_str=True` "
                        "to bypass this check."
                    )
        if update_value == "":
            raise ValueError(
                "`update_value` cannot be an empty string in `update_many` "
                "(rejected by the server); use `update_one()` to clear attributes "
                "to None."
            )
        for n, w in zip(["update_key", "query_key"], [update_key, query_key]):
            if isinstance(w, str) and (w.lower() != w):
                warnings.warn(
                    f"`{n}` ({w!r}) is not lowercase. Attributes created by `post()` "
                    "are stored lowercase, so `update_many()` will create or match "
                    f"a separate {w!r} attribute.",
                    UserWarning,
                    stacklevel=2,
                )
        cleaned = check_flexilims_validity({update_key: update_value})
        params = dict(
            type=datatype,
            project_id=project_id,
            update_key=update_key,
            update_value=cleaned[update_key],
        )
        if query_key is not None:
            params["query_key"] = query_key
        if query_value is not None:
            params["query_value"] = query_value

        address = "update-many"
        if strict_validation:
            params["strict_validation"] = "true"

        return self.safe_execute(
            "content", self.session.put, self.base_url + address, params=params
        )

    def post(
        self,
        datatype,
        name,
        attributes,
        project_id=None,
        origin_id=None,
        strict_validation=True,
    ):
        """Create a new entry in the database

        Args:
            datatype: entity type on flexilims
            name: new name for this entity. Must be unique
            attributes: dictionary of attributes to update the entity. Any
                        mangodb-compatible element (including nested dictionary) is
                        supported
            project_id: hexadecimal project id. Use self.project if None.
            origin_id: (optional) hexadecimal id of the origin for this entity
            strict_validation: (True by default) if True, check that all attributes are
                               defined in the lab settings

        Returns: reply from flexilims
        """

        if project_id is None:
            project_id = self.project_id
        assert isinstance(project_id, str)
        assert isinstance(attributes, dict)

        # Operon supports None (JSON null), {}, and [] natively; convert tuples to
        # lists, NaN to None (requests refuses non-standard JSON NaN), and validate
        # BSON keys.
        attributes = check_flexilims_validity(attributes)

        json_data = dict(
            type=datatype, name=name, project_id=project_id, attributes=attributes
        )
        if origin_id is not None:
            json_data["origin_id"] = origin_id

        address = "save"
        params = {"strict_validation": "true"} if strict_validation else None

        return self.safe_execute(
            "json",
            self.session.post,
            self.base_url + address,
            params=params,
            json=json_data,
        )

    def safe_execute(self, mode, function, *args, **kwargs):
        """Execute a function and update the token if needed

        Args:
            mode: 'json' or 'content' to return the json or the content of the response
            function: function to execute
            *args: arguments to pass to the function
            **kwargs: keyword arguments to pass to the function
        Returns:
            json or content of the response
        """
        if mode not in ("json", "content"):
            raise ValueError("mode must be 'json' or 'content'")
        kwargs.setdefault("timeout", self.timeout)
        try:
            rep = function(*args, **kwargs)
            handled = self.handle_error(rep)
        except AuthenticationError:
            # try to update the token and retry
            self.update_token()
            rep = function(*args, **kwargs)
            handled = self.handle_error(rep)
        if handled is not None:
            return handled
        if mode == "json":
            return rep.json()
        return rep.content.decode("utf8")

    def delete(self, id=None, datatype=None, origin_name=None, project_id=None):
        """Delete an entity by id, or delete direct children by type and origin name.

        Supports two mutually exclusive modes:
        - By `id`: delete the single entity with that hexadecimal id.
        - By `datatype` and `origin_name` (plus `project_id`, defaulting to
          `self.project_id`): delete all direct children of type `datatype` whose
          origin has name `origin_name` (not recursive).

        Args:
            id: hexadecimal id of the entity to delete
            datatype: entity type to delete (used with `origin_name`)
            origin_name: name of the parent/origin entity (used with `datatype`)
            project_id: hexadecimal project id (used with `datatype` and `origin_name`;
                defaults to `self.project_id`)

        Returns:
            str: reply message from flexilims
        """
        by_id = id is not None
        by_origin = (
            datatype is not None or origin_name is not None or project_id is not None
        )
        if by_id and by_origin:
            raise ValueError(
                "Provide either `id` or (`datatype`, `origin_name`, `project_id`), "
                "not both."
            )
        if by_id:
            if not isinstance(id, str) or not id.strip():
                raise ValueError("`id` must be a non-empty string.")
            params = dict(id=id)
        elif datatype is not None and origin_name is not None:
            if not isinstance(datatype, str) or not datatype.strip():
                raise ValueError("`datatype` must be a non-empty string.")
            if not isinstance(origin_name, str) or not origin_name.strip():
                raise ValueError("`origin_name` must be a non-empty string.")
            if project_id is None:
                project_id = self.project_id
            if not isinstance(project_id, str) or not project_id.strip():
                raise ValueError(
                    "`project_id` must be a non-empty string (provided or set on the "
                    "session) when deleting by `datatype` and `origin_name`."
                )
            params = dict(project_id=project_id, type=datatype, origin_name=origin_name)
        else:
            raise ValueError(
                "Provide either `id` or both `datatype` and `origin_name`."
            )
        return self.safe_execute(
            "content", self.session.delete, self.base_url + "delete", params=params
        )

    def handle_error(self, rep):
        """handles responses that have a status code != 200"""
        if rep.status_code == 200:
            return
        # error handling:
        if rep.ok:
            warnings.warn(
                "Warning. Seems ok but I had an unknown status code %s. "
                "Will return the response object without interpreting it; "
                "see response.json() to (hopefully) get the data." % rep.status_code
            )
            return rep
        if rep.status_code == 400:
            error_dict = parse_error(rep.content)
            raise IOError("Error %d: %s" % (rep.status_code, error_dict["message"]))
        if rep.status_code == 404:
            url = getattr(rep, "url", None) or self.base_url
            raise IOError("Page not found: %s" % url)
        if rep.status_code in (401, 403):
            raise AuthenticationError("Forbidden. Are you logged in?")
        msg = ""
        content = getattr(rep, "content", b"")
        if content:
            parsed = parse_error(content)["message"].strip()
            if parsed:
                if len(parsed) > 500:
                    parsed = parsed[:500] + "..."
                msg = f": {parsed}"
        raise IOError(f"Unknown error with status code {rep.status_code}{msg}")

    @property
    def project_id(self):
        return self._project_id

    @project_id.setter
    def project_id(self, value):
        if value is not None:
            value = str(value)
            if not re.fullmatch(r"[0-9a-fA-F]{24}", value):
                raise FlexilimsError(
                    "project_id must be a 24-character hexadecimal string. Got %s"
                    % value
                )
        self._project_id = value


def parse_error(error_message):
    """Parse the error message from flexilims bad request

    The messages are html pages with a bold "Type", "Message" and "Description" fields
    """
    if isinstance(error_message, bytes):
        error_message = error_message.decode("utf8", errors="replace")
    regexp = (
        ".*<b>Type</b>(.*)</p><p><b>Message</b>(.*)</p><p><b>Description</b>(.*)</p>"
    )
    m = re.search(pattern=regexp, string=error_message, flags=re.DOTALL)
    if m is None:
        # Not the expected html page. Return the raw message rather than crashing so
        # that callers still get an IOError carrying what the server said.
        return {"type": "unknown", "message": error_message, "description": ""}
    return {name: v for name, v in zip(("type", "message", "description"), m.groups())}


def get_token(username, password, base_url=BASE_URL, timeout=DEFAULT_TIMEOUT):
    """Login to the database and create headers with the proper token"""
    try:
        rep = requests.post(
            base_url + "authenticate",
            auth=HTTPBasicAuth(username, password),
            timeout=timeout,
        )
    except requests.exceptions.ConnectionError:
        raise requests.exceptions.ConnectionError(
            "Cannot connect to flexilims. Are you on the Crick network?"
        )
    if rep.ok:
        token = rep.text
    elif rep.status_code in (401, 403):
        raise AuthenticationError(
            "Failed to authenticate. Got an error %d" % rep.status_code
        )
    else:
        raise IOError("Failed to authenticate. Got an error %d" % rep.status_code)

    headers = {"Authorization": "Bearer %s" % token}
    return headers
