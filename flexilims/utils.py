"""Utility functions useful for both online and offline FlexiLIMS."""

import math
import re
import warnings
from copy import deepcopy

import pandas as pd

SPECIAL_CHARACTERS = re.compile(r'[\',\.@"+=\-!#$%^&*<>?/\|}{~:]')


class FlexilimsError(Exception):
    """Error in flexilims code"""

    pass


class NameNotUniqueError(FlexilimsError, IOError):
    """An entity with this name already exists in the project.

    Also an `IOError` so that offline mode raises the same exception type as the online
    API (which reports duplicates as an `IOError` on HTTP 400).
    """

    pass


class AuthenticationError(Exception):
    """Authentication or authorization error (HTTP 401/403)."""

    pass


def check_flexilims_validity(attributes, warn_case=False):
    """Check that the data can be uploaded to flexilims

    - Return a cleaned copy with None / NaN replaced by [] (does not mutate input)
    - Crash if any dict key (top-level or nested) is invalid in MongoDB/BSON
      (contains '.' or starts with '$')
    - [optionally] Warn if top-level attribute names are not lowercase. This is a minor
        display issue; attributes defined in the lab design page will always be
        displayed with the same case.

    Args:
        attributes: dictionary to check
        warn_case: if True, warn if top-level attribute names are not lowercase

    Returns:
        dict: cleaned copy of `attributes`
    """
    cleaned = deepcopy(attributes)
    _replace_nones(cleaned)
    _validate_bson_keys(cleaned)
    if warn_case:
        for attr_name in cleaned:
            if isinstance(attr_name, str) and not attr_name.islower():
                warnings.warn(
                    "Warning. Attribute names are not case sensitive on the UI."
                    " `%s` might not appear online" % attr_name
                )
    return cleaned


def _validate_bson_keys(obj):
    """Recursively reject dict keys invalid in MongoDB/BSON ('.' or leading '$')."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and ("." in key or key.startswith("$")):
                raise FlexilimsError(
                    "Attribute names cannot contain '.' or start with '$'. "
                    "`%s` is invalid" % key
                )
            _validate_bson_keys(value)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _validate_bson_keys(item)


def _replace_nones(attributes):
    """Remove None in attributes

    None are not json compatible. To upload a non you need to upload an empty
    structure (either a list or a dict)

    Args:
        attributes: dictionary to clean (in place)

    Returns:
        None
    """

    for k, v in attributes.items():
        if isinstance(v, tuple):
            # make sure we have list to do in-place modification
            v = list(v)
            attributes[k] = v
        if isinstance(v, dict):
            _replace_nones(v)
        elif isinstance(v, list):
            _cleanlist(v)
        # we might have an empty dictionary or empty list
        if hasattr(v, "__iter__") and (not isinstance(v, str)) and (not len(v)):
            print(
                "Warning: %s is an empty structure and will be uploaded as `None`" % k
            )
        if v is None:
            print("Setting `%s` to None. Reply will contain an empty list" % k)
            attributes[k] = []
        elif isinstance(v, float) and math.isnan(v):
            print("Setting `%s` to None. Reply will contain an empty list" % k)
            attributes[k] = []


def _cleanlist(list2clean):
    """Check recursively if the list contains None or dict and replace them

    Args:
        list2clean: a list of elements

    Returns:
        None (changes in place)

    """
    for index, element in enumerate(list2clean):
        if isinstance(element, tuple):
            element = list(element)
            list2clean[index] = element
        if isinstance(element, list):
            _cleanlist(element)
        elif isinstance(element, dict):
            _replace_nones(element)
        elif element is None or (isinstance(element, float) and math.isnan(element)):
            print("Setting a list element to None. Reply will contain an empty list")
            list2clean[index] = []
    assert all(
        e is not None and not (isinstance(e, float) and math.isnan(e))
        for e in list2clean
    )


def format_results(results):
    """Make request output a nice DataFrame

    This will crash if any attribute is also present in the flexilims reply,
    i.e. if an attribute is named:
    'id', 'type', 'name', 'incrementalId', 'createdBy', 'dateCreated',
    'origin_id', 'objects', 'customEntities', or 'project'

    Args:
        results (:obj:`list` of :obj:`dict`): Flexilims reply

    Returns:
        :py:class:`pandas.DataFrame`: Reply formatted as a DataFrame

    """
    formatted = []
    for result in results:
        row = {k: v for k, v in result.items() if k != "attributes"}
        for attr_name, attr_value in result["attributes"].items():
            if attr_name in row:
                raise FlexilimsError(
                    "An entity should not have %s as attribute" % attr_name
                )
            row[attr_name] = attr_value
        formatted.append(row)
    return pd.DataFrame(formatted)
