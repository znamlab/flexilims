# Flexilims repository

[![CI](https://github.com/znamlab/flexilims/actions/workflows/python-uv-ci.yml/badge.svg)](https://github.com/znamlab/flexilims/actions/workflows/python-uv-ci.yml)
[![Build and publish](https://github.com/znamlab/flexilims/actions/workflows/gitlab-pypi-publish.yml/badge.svg)](https://github.com/znamlab/flexilims/actions/workflows/gitlab-pypi-publish.yml)

Operon (the rebranded release of Flexilims) is a laboratory database software written and maintained by the database team
of the Crick. The Operon web interface can be accessed at https://operon.thecrick.org/. Mike Gavrielides wrote an API. The documentation is here: https://operon.thecrick.org/api/docs.
This repository defines Python wrappers to use the API.

# flexilims

This package contains a class with generic wrapper to the flexilims get/put/post request. It should not depend on particular local schema.

## Valid data types and server behavior

Data for `post()` and `update_one()` is sent as JSON, while `update_many()` sends `update_value` as a URL query parameter. The Operon server (Grails/MongoDB) enforces different rules for top-level vs. nested attributes and across endpoints.

### Valid types (uploaded as is)

Most basic JSON-compatible datatypes work as expected in `post()` and `update_one()`:

- `None` (`null`).
- `str` (including empty strings `""`, with caveats in `update_one()` below).
- Finite numbers (`int` or `float`, except `NaN`/`±inf`).
- `bool`.
- `list` (including empty `[]`) and `dict` (including empty `{}`).
- Nested structures of the above.

### Converted types (`post()` and `update_one()`)

Some types are converted by `flexilims` before upload and come back as a different type on a subsequent `get()` request:

- `tuple` becomes a `list`.
- `float("nan")` is converted to `None` (`null`) at all levels by `flexilims` (since standard JSON/`requests` rejects `NaN`).
- **Note**: Operon stores `None`, `{}`, and `[]` natively and preserves them on both immediate replies and subsequent `get()` calls.

### Attribute names (top-level vs. nested)

- **Case sensitivity**:
  - `post()` (`POST /save`) **lowercases all top-level attribute names** (e.g., `"CamelKey"` is stored as `"camelkey"`), while **preserving case inside nested dicts**.
  - `update_one()` (`PUT /update-one`) and `update_many()` (`PUT /update-many`) **preserve attribute name case** at all levels. Updating `"CamelKey"` after posting `"CamelKey"` therefore creates a separate `"CamelKey"` attribute alongside `"camelkey"`.
- **Allowed characters**:
  - Spaces and most punctuation (e.g., `-`, `/`, `:`, `'`) are allowed at all levels.
  - While Operon's `POST /save` no longer rejects `.` or `$` directly, `$`-prefixed keys still fail `update_one()` (HTTP 400 MongoDB `WriteError`) and `update_many()` (HTTP 500), and `.`-containing keys fail `get(query_key=...)` lookups and create nested dicts in `update_many()`. `flexilims` therefore continues to reject keys containing `.` or starting with `$` at **all** levels (top-level and nested dicts) in `check_flexilims_validity()`.
  - Values and entity `name`s have no character restrictions (e.g., `"PZAG23.3d"` is stored unchanged).

### Empty strings (`""`) and `null` across endpoints

| Endpoint | Top-level `""` | Nested `""` | `None` / `float("nan")` | `[]` / `{}` |
| --- | --- | --- | --- | --- |
| `post()` | `""` | `""` | `None` | `[]` / `{}` |
| `update_one(allow_nulls=True)` *(default)* | `None` | `""` | `None` | `[]` / `{}` |
| `update_one(allow_nulls=False)` | Ignored *(note: some attribute names may still trigger a server HTTP 500)* | `""` | `None` | `[]` / `{}` |
| `update_many()` | Rejected (HTTP 400) | N/A | Rejected (`TypeError` / HTTP 400) | Rejected (`TypeError` / HTTP 400) |

- Note that `update_one()` replaces a nested `dict` wholesale rather than deep-merging it.
- `update_many()` passes `update_value` and `query_value` as URL query parameters: all updated values are stored as **strings** (e.g., `42` becomes `"42"`, `False` becomes `"False"`), and `query_value` only matches **string-typed** attributes (e.g., `query_value="42"` will not match a stored integer `42`). Empty/null values (`None`, `NaN`, `""`, `[]`, `{}`) are rejected by the server with HTTP 400 (even with `allow_nulls=true`). By default, `update_many()` raises `TypeError` for non-`str` arguments (pass `allow_non_str=True` to bypass) and `ValueError` for `update_value=""`. Use `update_one()` for typed values or to clear attributes to `None`.

### Invalid types

Trying to upload these types will raise an error:

- `float("inf")` and `float("-inf")` (at any nesting level; `flexilims` raises `FlexilimsError` online and offline, because Operon would otherwise accept the non-standard JSON `Infinity` and silently store it as the string `"Infinity"`)
- `complex`
- `set`/`frozenset`
- `bytes`
- `range`
- Almost any other non built-in types (`np.array`, `pd.DataFrame`, etc.)

## Basic use

### Authentication

To connect to flexilims you must be on the Crick network (or vpn to it). Your flexilims username and password can be used to get a token than must then be provided in the headers of any subsequent request.

The simplest way to do that is to create a `Flexilims` object that will handle the authentication. It can also have a default project to avoid re-entering the id at every request.

```python
import flexilims.main as flm

session = flm.Flexilims(
    username="MyUserName",
    password="Password",
    project_id="000000000000000000000000",
)
```


### Reading data: Get request

The `session` can then be used to get data of any type:

```python
# Get request:
results = session.get(datatype="mouse")
```

`results` will be a list of dictionaries with each element being one `mouse` in that case.
You can specify the `project_id` in the call to get if you didn't set it at session
creation (or if you want to access a different project for this request). It is possible
to query a selection of the datatype, see docstring for documentation.

You can paginate results using `limit` and `offset`, or search for entities across all
projects by setting `cross_project_entity=True`:

```python
# Limit and paginate results:
results = session.get(datatype="session", limit=10, offset=20)

# Get entities across all projects:
results = session.get(datatype="mouse", cross_project_entity=True)
```

The database is hierarchical, each entity has an origin. The list of children from one
entity can be obtained using `get_children`:

```python
# Get the database entries for all children of one entity
children = session.get_children(id="000000000000000000000000")
```

## Add new data: post request

New entries can be created with the post request. Once again, it's a simple call of a session method:

```
now = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
session.post(datatype='mouse', name='test_ran_on_%s' % now, attributes=dict(age=12))
```

The parent of the entity can be specified using the `origin_id` keyword. See docstring for more information.

### Updating data: put request

Similarly one can update existing elements. You can update one entry using `update_one`:

```
rep = session.update_one(id=entity_id, datatype='recording', strict_validation=False)
```

Entities can only be identify by hexadecimal id. Name, origin_id or attributes can be changed. See docstring for more details

You can also update multiple entries all at once:

```
rep = session.update_many(datatype='session', update_key='test_attribute', update_value='new_value')
```

This should print something like:
```
'updated successfully 5 items of type session with test_attribute=new_value'
```
That's obviously dangerous as you rarely want to have the same `new_value` for everyone. You can select which element to update by using the `query_key`/`query_value` pair but that can query only attributes.

```python
rep = session.update_many(
    datatype="session",
    query_key="test_uniq",
    query_value="unique",
    update_key="test_uniq",
    update_value="unique",
)
```

### Deleting data: delete request

You can delete a single entity by its hexadecimal `id`, or delete all direct children of a
given `datatype` under an `origin_name` (non-recursive):

```python
# Delete a single entity by id
session.delete(id="000000000000000000000000")

# Delete all direct 'recording' children of 'my_session' in the current project
session.delete(datatype="recording", origin_name="my_session")
```

### Offline Mode

It is possible to use flexilims without a connection to the database. To do so, you first need to download a copy of the database locally.

#### Downloading the database

You can download the database (or a subset of it) to a json file using `download_database`.

```python
import json
import flexilims.main as flm
from flexilims.offline import download_database

# Credentials are required to download the database
session = flm.Flexilims(
    username="MyUserName",
    password="Password",
    project_id="000000000000000000000000",
)

# Download the database, here only mouse and session datatypes
data = download_database(
    session, types=["mouse", "sample", "recording", "session", "dataset"]
)

# Save to a file
with open("my_database.json", "w") as f:
    json.dump(data, f)
```

#### Using offline mode

Once you have the json file, you can initialize an offline session. This session will
behave exactly like a normal session but will read from the file instead of the
database.

```python
from flexilims.offline import OfflineFlexilims

# Initialize the offline session
session = OfflineFlexilims("my_database.json")

# Use it as a normal session
mice = session.get(datatype="mouse")
```

Note that `post` and `update` requests will modify the loaded data but will NOT by
default save the changes to the json file. To do so you need to initialize the session
with `edit_file=True`.

```python
session = OfflineFlexilims("my_database.json", edit_file=True)
# This will modify the file 'my_database.json'
session.update_one(id="000000000000000000000000", name="new_name")
```

#### Caching

`OfflineFlexilims` caches its flattened view of the database (used internally by `get`,
`get_children` and `_find_entity`) instead of rebuilding it from the raw json tree on
every call. The cache is invalidated automatically whenever the data changes, i.e.
after `post()`, after `update_one()`, and whenever the `json_file` attribute is (re)set.

If you edit `my_database.json` on disk outside of the session (or another process
changes it) and want the running session to pick up those changes, reassign
`json_file` to force a reload from disk and clear the cache:

```python
# Reload the data from disk and reset the cache
session.json_file = session.json_file
```

### Utilities

Other request are provided:

#### Get children

Returns all children from an entity

#### Get project info

List existing projects and their attributes

## Contributing

Create the development environment from the lockfile:

```bash
uv sync --group dev
```

Run the regular test and quality checks with:

```bash
uv run pytest
uv run ruff format --check
uv run ruff check
uv run ty check
```

The default test suite is network-free. Tests marked `integration` access the
Operon test service (`http://operon.thecrick.test/api/`) and are skipped unless
explicitly enabled. To run them, connect to the Crick network (or VPN), install
and configure `flexiznam` so it can retrieve your Operon/Flexilims credentials,
then run:

```bash
uv run pytest --run-integration
```
