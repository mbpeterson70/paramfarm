import argparse

from paramfarm.params_collection import ParamsCollection


def add_params_arguments(parser: argparse.ArgumentParser, allow_extras_flag: bool = True) -> None:
    """Add -p/--params FILE..., --set SECTION.KEY=VALUE (repeatable) and optionally --allow-extra-params."""
    parser.add_argument(
        "-p",
        "--params",
        nargs="+",
        required=True,
        metavar="YAML",
        help="params files; later files override earlier ones key by key",
    )
    parser.add_argument(
        "--set",
        dest="params_overrides",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="override one value after all files (value parsed as YAML); repeatable",
    )
    if allow_extras_flag:
        parser.add_argument(
            "--allow-extra-params",
            action="store_true",
            help="ignore params sections this pipeline does not read",
        )


def load_from_args(collection: type[ParamsCollection], args: argparse.Namespace) -> ParamsCollection:
    """Load a ParamsCollection from arguments added by add_params_arguments."""
    return collection.load(
        args.params, args.params_overrides, allow_extras=getattr(args, "allow_extra_params", False)
    )
