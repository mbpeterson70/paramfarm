import enum
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Dict, List, Literal, Optional, Tuple

import numpy as np
import pytest

from paramfarm import ParamsBase, ParamsError


class Mode(enum.Enum):
    FAST = "fast"
    SLOW = "slow"


@dataclass
class Inner(ParamsBase):
    params_key: ClassVar[str] = "inner"
    x: float = 1.0
    tags: List[str] = field(default_factory=list)


@dataclass
class Demo(ParamsBase):
    params_key: ClassVar[str] = "demo"
    n: int = 3
    rate: float = 0.5
    name: str = "a"
    on: bool = True
    maybe: Optional[int] = None
    union: int | None = None
    mode: Mode = Mode.FAST
    kind: Literal["salad", "anyloc"] = "anyloc"
    items: List[int] = field(default_factory=lambda: [1, 2])
    pair: Tuple[float, float] = (0.0, 1.0)
    table: Dict[str, float] = field(default_factory=dict)
    inner: Inner = field(default_factory=Inner)
    path: Path = Path("~/weights")
    maybe_path: Optional[Path] = None


def write(tmp_path, text, name="p.yaml"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_missing_section_gives_defaults_and_is_logged(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="paramfarm"):
        p = Demo.load(write(tmp_path, "other:\n  a: 1\n"))
    assert p == Demo.from_dict({})
    assert "'demo' not given" in caplog.text


def test_empty_section_gives_defaults(tmp_path):
    assert Demo.load(write(tmp_path, "demo:\n")) == Demo.from_dict({})


def test_no_files_gives_defaults():
    assert Demo.load() == Demo.from_dict({})


def test_sections_of_other_classes_are_ignored_by_a_single_class_load(tmp_path):
    assert Demo.load(write(tmp_path, "demo:\n  n: 7\nother:\n  a: 1\n")).n == 7


def test_unknown_key_is_an_error_that_suggests_the_closest_field():
    with pytest.raises(ParamsError, match=r"demo: unknown key\(s\) 'rtae' \(did you mean 'rate'\?\)"):
        Demo.from_dict({"rtae": 1.0})


def test_unknown_key_in_nested_dataclass_names_its_path():
    with pytest.raises(ParamsError, match=r"demo.inner: unknown key\(s\) 'y'"):
        Demo.from_dict({"inner": {"y": 1}})


@pytest.mark.parametrize(
    "key, value",
    [
        ("n", "3"),
        ("n", 3.5),
        ("n", True),
        ("rate", "fast"),
        ("rate", True),
        ("name", 5),
        ("on", 1),
        ("on", "yes please"),
        ("n", None),
        ("mode", "medium"),
        ("kind", "netvlad"),
        ("items", 5),
        ("items", [1, "x"]),
        ("pair", [1.0]),
        ("table", [1, 2]),
        ("inner", 3),
        ("path", 5),
    ],
)
def test_value_that_does_not_match_its_annotation_is_an_error(key, value):
    with pytest.raises(ParamsError, match=f"demo.{key}"):
        Demo.from_dict({key: value})


def test_float_field_accepts_int_and_numeric_strings_pyyaml_leaves_as_strings(tmp_path):
    assert Demo.from_dict({"rate": 2}).rate == 2.0 and isinstance(Demo.from_dict({"rate": 2}).rate, float)
    assert Demo.load(write(tmp_path, "demo:\n  rate: 1e-3\n")).rate == 1e-3


def test_optional_fields_accept_none_and_values():
    p = Demo.from_dict({"maybe": None, "union": 4})
    assert p.maybe is None and p.union == 4


def test_enum_accepts_value_or_name():
    assert Demo.from_dict({"mode": "slow"}).mode is Mode.SLOW
    assert Demo.from_dict({"mode": "SLOW"}).mode is Mode.SLOW


def test_containers_are_converted():
    p = Demo.from_dict({"items": (4, 5), "pair": [2, 3], "table": {"a": 1}})
    assert p.items == [4, 5] and p.pair == (2.0, 3.0) and p.table == {"a": 1.0}


def test_nested_dataclass_is_built_from_a_mapping():
    p = Demo.from_dict({"inner": {"x": 2, "tags": ["t"]}})
    assert p.inner == Inner(x=2.0, tags=["t"])


def test_path_fields_expand_home_and_environment_variables(monkeypatch):
    monkeypatch.setenv("DATA_ROOT", "/data")
    p = Demo.from_dict({"path": "$DATA_ROOT/run1", "maybe_path": "~/x"})
    assert p.path == Path("/data/run1")
    assert p.maybe_path == Path.home() / "x"


def test_path_defaults_are_expanded_too():
    assert Demo.from_dict({}).path == Path.home() / "weights"


def test_unset_environment_variable_in_a_path_is_an_error(monkeypatch):
    monkeypatch.delenv("NOT_SET_ANYWHERE", raising=False)
    with pytest.raises(ParamsError, match="unset environment variable"):
        Demo.from_dict({"path": "$NOT_SET_ANYWHERE/x"})


def test_required_field_without_default_must_be_set():
    @dataclass
    class Req(ParamsBase):
        params_key: ClassVar[str] = "req"
        must: int

    with pytest.raises(ParamsError, match="req.must: required"):
        Req.from_dict({})
    assert Req.from_dict({"must": 1}).must == 1


def test_error_in_post_init_is_raised_not_replaced_by_defaults():
    @dataclass
    class Validated(ParamsBase):
        params_key: ClassVar[str] = "validated"
        k: int = 1

        def __post_init__(self):
            if self.k < 0:
                raise RuntimeError("k must be >= 0")

    with pytest.raises(ParamsError, match="validated: RuntimeError: k must be >= 0"):
        Validated.from_dict({"k": -1})


def test_params_key_declared_as_a_field_is_an_error():
    @dataclass
    class Wrong(ParamsBase):
        params_key: str = "wrong"

    with pytest.raises(ParamsError, match="ClassVar"):
        Wrong.from_dict({})


def test_missing_params_key_is_an_error():
    @dataclass
    class NoKey(ParamsBase):
        a: int = 1

    with pytest.raises(ParamsError, match="must set params_key"):
        NoKey.load()


def test_non_dataclass_is_an_error():
    class NotDc(ParamsBase):
        params_key: ClassVar[str] = "notdc"

    with pytest.raises(ParamsError, match="must be a @dataclass"):
        NotDc.load()


def test_override_for_another_section_is_an_error():
    with pytest.raises(ParamsError, match="does not read"):
        Demo.load(overrides=["other.a=1"])


def test_override_applies_to_own_section(tmp_path):
    assert Demo.load(write(tmp_path, "demo:\n  n: 1\n"), overrides=["demo.n=9"]).n == 9


def test_to_yaml_round_trips(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_ROOT", "/data")
    p = Demo.from_dict(
        {"n": 5, "mode": "slow", "pair": [1, 2], "inner": {"tags": ["a"]}, "path": "$DATA_ROOT"}
    )
    p.to_yaml(tmp_path / "out.yaml")
    assert Demo.load(tmp_path / "out.yaml") == p


def test_ndarray_field_and_round_trip(tmp_path):
    @dataclass
    class WithArray(ParamsBase):
        params_key: ClassVar[str] = "arr"
        T: np.ndarray = field(default_factory=lambda: np.eye(4))

    p = WithArray.from_dict({"T": [[1, 2], [3, 4]]})
    assert isinstance(p.T, np.ndarray) and p.T.dtype == float and p.T.shape == (2, 2)
    p.to_yaml(tmp_path / "a.yaml")
    assert np.array_equal(WithArray.load(tmp_path / "a.yaml").T, p.T)
    assert np.array_equal(WithArray.from_dict({}).T, np.eye(4))


def test_builtin_generics_behave_like_typing_aliases():
    @dataclass
    class Modern(ParamsBase):
        params_key: ClassVar[str] = "modern"
        items: list[int] = field(default_factory=list)
        pair: tuple[float, float] = (0.0, 0.0)
        table: dict[str, float] = field(default_factory=dict)
        maybe: int | None = None
        maybe_path: Path | None = None

    p = Modern.from_dict({"items": (1, 2), "pair": [1, 2], "table": {"a": 1}, "maybe_path": "~/x"})
    assert p == Modern(items=[1, 2], pair=(1.0, 2.0), table={"a": 1.0}, maybe_path=Path.home() / "x")
    with pytest.raises(ParamsError, match="modern.items"):
        Modern.from_dict({"items": ["x"]})


def test_variables_whose_values_contain_variables_and_tilde_expand_fully(monkeypatch):
    monkeypatch.setenv("TOPLEVEL", "~/here/")
    monkeypatch.setenv("MYDIR", "$TOPLEVEL/a/b/c")
    assert Demo.from_dict({"path": "${MYDIR}/"}).path == Path.home() / "here" / "a" / "b" / "c"
    assert Demo.from_dict({"path": "$TOPLEVEL/x"}).path == Path.home() / "here" / "x"


def test_tilde_not_at_the_start_is_left_alone(monkeypatch):
    monkeypatch.setenv("PREFIX", "/data")
    assert Demo.from_dict({"path": "$PREFIX/~/x"}).path == Path("/data/~/x")


def test_unset_variable_error_names_the_variable(monkeypatch):
    monkeypatch.setenv("OUTER", "${NOT_SET_ANYWHERE}/b")
    monkeypatch.delenv("NOT_SET_ANYWHERE", raising=False)
    with pytest.raises(ParamsError, match=r"unset environment variable\(s\) \['NOT_SET_ANYWHERE'\]"):
        Demo.from_dict({"path": "$OUTER/c"})


def test_variables_that_refer_to_each_other_are_an_error(monkeypatch):
    monkeypatch.setenv("LOOP_A", "$LOOP_B/x")
    monkeypatch.setenv("LOOP_B", "$LOOP_A/y")
    with pytest.raises(ParamsError, match="cycle"):
        Demo.from_dict({"path": "$LOOP_A"})
