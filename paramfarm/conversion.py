"""Checking and converting loaded values against dataclass field annotations."""

import dataclasses
import difflib
import enum
import inspect
import os
import re
import types
import typing
from pathlib import PurePath
from typing import Any

from paramfarm.errors import ParamsError

_UNION_TYPES = (typing.Union, types.UnionType)


def _name(var_type) -> str:
    return getattr(var_type, "__name__", None) or str(var_type).replace("typing.", "")


def _is_ndarray(var_type) -> bool:
    return getattr(var_type, "__module__", "") == "numpy" and getattr(var_type, "__name__", "") == "ndarray"


_VAR = re.compile(r"\$(\w+|\{[^}]*\})")
_MAX_EXPANSION_DEPTH = 32


def expand_path(value: str, param_path: str) -> str:
    """Expand $VARS and ~ in a path, repeatedly, so variables whose values contain other variables
    or ~ resolve fully. An unset variable or a cycle of variables is an error."""
    out = value
    for _ in range(_MAX_EXPANSION_DEPTH):
        nxt = os.path.expanduser(os.path.expandvars(out))
        if nxt == out:
            break
        out = nxt
    else:
        raise ParamsError(
            f"{param_path}: environment variables in path {value!r} refer to each other in a cycle"
        )
    unset = [m.strip("{}") for m in _VAR.findall(out)]
    if unset:
        raise ParamsError(f"{param_path}: unset environment variable(s) {unset} in path {value!r}")
    if "$" in out:
        raise ParamsError(f"{param_path}: cannot expand '$' in path {value!r}")
    return out


def check_and_convert(value: Any, var_type: Any, param_path: str) -> Any:
    """Check a value loaded from YAML against a field's type annotation and return it as that type.

    value is the raw YAML value, var_type is the annotation (e.g. int, list[int], Path | None, a nested
    params dataclass) and param_path is the dotted path used in errors (e.g. "vpr.top_k"). Containers
    and nested dataclasses are checked item by item; conversions are lossless only (int -> float, str
    -> Path), and anything else that doesn't match raises ParamsError naming the param_path.

    Supported var_types: Any, bool, int, float, str, Path, Enum, Literal, Optional / unions, list,
    tuple, dict, numpy.ndarray, nested dataclasses, and any other class (checked with isinstance).
    """
    if var_type is Any or var_type is object:
        return value
    origin, args = typing.get_origin(var_type), typing.get_args(var_type)

    if origin in _UNION_TYPES:
        if value is None:
            if types.NoneType in args:
                return None
            raise ParamsError(f"{param_path}: None is not allowed for {_name(var_type)}")
        for a in args:
            if a is types.NoneType:
                continue
            try:
                return check_and_convert(value, a, param_path)
            except ParamsError:
                pass
        raise ParamsError(f"{param_path}: {value!r} does not match {_name(var_type)}")

    if value is None:
        raise ParamsError(f"{param_path}: None is not allowed for {_name(var_type)}; annotate it Optional")

    if origin is typing.Literal:
        if any(value == a and value.__class__ is a.__class__ for a in args):
            return value
        raise ParamsError(f"{param_path}: {value!r} is not one of {list(args)}")

    if origin is list or var_type is list:
        if not isinstance(value, (list, tuple)):
            raise ParamsError(f"{param_path}: expected a list, got {value!r}")
        item = args[0] if args else Any
        return [check_and_convert(v, item, f"{param_path}[{i}]") for i, v in enumerate(value)]

    if origin is tuple or var_type is tuple:
        if not isinstance(value, (list, tuple)):
            raise ParamsError(f"{param_path}: expected a list, got {value!r}")
        if not args or (len(args) == 2 and args[1] is Ellipsis):
            item = args[0] if args else Any
            return tuple(check_and_convert(v, item, f"{param_path}[{i}]") for i, v in enumerate(value))
        if len(value) != len(args):
            raise ParamsError(f"{param_path}: expected {len(args)} items, got {len(value)}")
        return tuple(
            check_and_convert(v, a, f"{param_path}[{i}]") for i, (v, a) in enumerate(zip(value, args))
        )

    if origin is dict or var_type is dict:
        if not isinstance(value, dict):
            raise ParamsError(f"{param_path}: expected a mapping, got {value!r}")
        key_type, value_type = args if args else (Any, Any)
        return {
            check_and_convert(k, key_type, f"{param_path} key {k!r}"): check_and_convert(
                v, value_type, f"{param_path}.{k}"
            )
            for k, v in value.items()
        }

    if _is_ndarray(var_type):
        import numpy as np

        try:
            return np.asarray(value, dtype=float)
        except (TypeError, ValueError) as e:
            raise ParamsError(f"{param_path}: cannot make an array from {value!r}") from e

    if not inspect.isclass(var_type):
        raise ParamsError(f"{param_path}: unsupported annotation {var_type!r}")

    if dataclasses.is_dataclass(var_type):
        if isinstance(value, var_type):
            value = {f.name: getattr(value, f.name) for f in dataclasses.fields(var_type) if f.init}
        return build_dataclass(var_type, value, param_path)

    if issubclass(var_type, enum.Enum):
        if isinstance(value, var_type):
            return value
        for m in var_type:
            if m.value == value or m.name == value:
                return m
        raise ParamsError(f"{param_path}: {value!r} is not one of {[m.value for m in var_type]}")

    if issubclass(var_type, PurePath):
        if isinstance(value, (str, os.PathLike)):
            return var_type(expand_path(os.fspath(value), param_path))
        raise ParamsError(f"{param_path}: expected a path, got {value!r}")

    if var_type is bool:
        if isinstance(value, bool):
            return value
        raise ParamsError(f"{param_path}: expected true/false, got {value!r}")

    if var_type is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise ParamsError(f"{param_path}: expected an int, got {value!r}")

    if var_type is float:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
        raise ParamsError(f"{param_path}: expected a number, got {value!r}")

    if var_type is str:
        if isinstance(value, str):
            return value
        raise ParamsError(f"{param_path}: expected a string, got {value!r} (quote it in YAML)")

    if isinstance(value, var_type):
        return value
    raise ParamsError(f"{param_path}: expected {_name(var_type)}, got {value!r}")


def build_dataclass(cls: type, data: Any, param_path: str) -> Any:
    """Construct dataclass cls from a mapping: unknown keys and missing required fields are errors,
    every value (defaults included) goes through check_and_convert, and any error from the
    constructor or __post_init__ is raised as a ParamsError naming the param_path."""
    if not isinstance(data, dict):
        raise ParamsError(f"{param_path}: expected a mapping of {cls.__name__} fields, got {data!r}")
    hints = typing.get_type_hints(cls)
    fields = {f.name: f for f in dataclasses.fields(cls) if f.init}
    unknown = [k for k in data if k not in fields]
    if unknown:
        hint = "; ".join(
            f"{k!r}"
            + (f" (did you mean {m[0]!r}?)" if (m := difflib.get_close_matches(str(k), fields, n=1)) else "")
            for k in unknown
        )
        raise ParamsError(f"{param_path}: unknown key(s) {hint}. {cls.__name__} fields: {sorted(fields)}")
    kwargs = {}
    for name, f in fields.items():
        if name in data:
            value = data[name]
        elif f.default is not dataclasses.MISSING:
            value = f.default
        elif f.default_factory is not dataclasses.MISSING:
            value = f.default_factory()
        else:
            raise ParamsError(f"{param_path}.{name}: required and not set")
        kwargs[name] = check_and_convert(value, hints[name], f"{param_path}.{name}")
    try:
        return cls(**kwargs)
    except ParamsError:
        raise
    except Exception as e:
        raise ParamsError(f"{param_path}: {e.__class__.__name__}: {e}") from e


def to_plain(value: Any) -> Any:
    """Convert a params value to YAML-safe builtins (dataclasses, paths, enums, tuples, arrays)."""
    if dataclasses.is_dataclass(value) and not inspect.isclass(value):
        return {f.name: to_plain(getattr(value, f.name)) for f in dataclasses.fields(value) if f.init}
    if isinstance(value, enum.Enum):
        return to_plain(value.value)
    if isinstance(value, PurePath):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    if isinstance(value, dict):
        return {to_plain(k): to_plain(v) for k, v in value.items()}
    if hasattr(value, "tolist") and value.__class__.__module__ == "numpy":
        return value.tolist()
    return value
