import textwrap

import pytest

from paramfarm import ParamsError, deep_merge, merge_sources, parse_override, read_yaml


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(textwrap.dedent(text))
    return p


def test_overlay_example_from_design_discussion(tmp_path):
    defaults = write(
        tmp_path,
        "defaults.yaml",
        """
        p1:
          p1.1: a
          p1.2: a
        p2:
          p2.1: a
          p2.2: a
    """,
    )
    first = write(
        tmp_path,
        "first.yaml",
        """
        p1:
          p1.2: b
    """,
    )
    second = write(
        tmp_path,
        "second.yaml",
        """
        p1:
          p1.1: c
        p2:
          p2.1: b
    """,
    )
    assert merge_sources([defaults, first, second]) == {
        "p1": {"p1.1": "c", "p1.2": "b"},
        "p2": {"p2.1": "b", "p2.2": "a"},
    }


def test_nested_mappings_merge_at_every_level():
    base = {"s": {"a": {"x": 1, "y": 2}, "b": 3}}
    assert deep_merge(base, {"s": {"a": {"y": 20}}}) == {"s": {"a": {"x": 1, "y": 20}, "b": 3}}


def test_lists_are_replaced_whole():
    assert deep_merge({"s": {"l": [1, 2, 3]}}, {"s": {"l": [9]}}) == {"s": {"l": [9]}}


def test_explicit_null_replaces_value():
    assert deep_merge({"s": {"a": 1}}, {"s": {"a": None}}) == {"s": {"a": None}}


def test_scalar_replaces_mapping_and_mapping_replaces_scalar():
    assert deep_merge({"s": {"a": {"x": 1}}}, {"s": {"a": 5}}) == {"s": {"a": 5}}
    assert deep_merge({"s": {"a": 5}}, {"s": {"a": {"x": 1}}}) == {"s": {"a": {"x": 1}}}


def test_merge_does_not_modify_inputs():
    base, update = {"s": {"a": [1]}}, {"s": {"b": 2}}
    out = deep_merge(base, update)
    out["s"]["a"].append(2)
    assert base == {"s": {"a": [1]}} and update == {"s": {"b": 2}}


def test_duplicate_key_in_a_file_is_an_error(tmp_path):
    f = write(
        tmp_path,
        "dup.yaml",
        """
        s:
          a: 1
          a: 2
    """,
    )
    with pytest.raises(ParamsError, match="duplicate key 'a'"):
        read_yaml(f)


def test_duplicate_section_in_a_file_is_an_error(tmp_path):
    f = write(
        tmp_path,
        "dup.yaml",
        """
        s:
          a: 1
        s:
          b: 2
    """,
    )
    with pytest.raises(ParamsError, match="duplicate key 's'"):
        read_yaml(f)


def test_empty_file_is_no_sections(tmp_path):
    assert read_yaml(write(tmp_path, "empty.yaml", "")) == {}


def test_file_that_is_not_a_mapping_is_an_error(tmp_path):
    with pytest.raises(ParamsError, match="top level must be a mapping"):
        read_yaml(write(tmp_path, "list.yaml", "- a\n- b\n"))


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        merge_sources([tmp_path / "nope.yaml"])


@pytest.mark.parametrize(
    "text, expected",
    [
        ("s.a=5", {"s": {"a": 5}}),
        ("s.a=5.0", {"s": {"a": 5.0}}),
        ("s.a=hello", {"s": {"a": "hello"}}),
        ("s.a='5'", {"s": {"a": "5"}}),
        ("s.a=[1, 2]", {"s": {"a": [1, 2]}}),
        ("s.a.b=true", {"s": {"a": {"b": True}}}),
        ("s.a=null", {"s": {"a": None}}),
        ("s.a=x=y", {"s": {"a": "x=y"}}),
    ],
)
def test_override_values_are_parsed_as_yaml(text, expected):
    assert parse_override(text) == expected


@pytest.mark.parametrize("text", ["s.a", "=5", "s..a=1", "s.=1"])
def test_malformed_override_is_an_error(text):
    with pytest.raises(ParamsError):
        parse_override(text)


def test_overrides_apply_after_all_files_in_order(tmp_path):
    f1 = write(tmp_path, "1.yaml", "s:\n  a: 1\n  b: 1\n")
    f2 = write(tmp_path, "2.yaml", "s:\n  a: 2\n")
    assert merge_sources([f1, f2], ["s.a=3", "s.b=4", "s.a=5"]) == {"s": {"a": 5, "b": 4}}


def test_single_file_path_is_accepted(tmp_path):
    f = write(tmp_path, "1.yaml", "s:\n  a: 1\n")
    assert merge_sources(f) == merge_sources(str(f)) == {"s": {"a": 1}}
