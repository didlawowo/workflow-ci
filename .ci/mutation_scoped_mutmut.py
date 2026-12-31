"""Run Mutmut on the planned sources only.

Mutmut stages the mutants of every file under ``source_paths`` before it runs
the requested keys, then replays the whole test suite on that instrumented
tree. On a large consumer both steps last tens of minutes for files the pull
request never touches. Other files are still copied, unmodified.

The consumer configuration files stay untouched: they are part of the reviewed
revision, and Mutmut offers no command-line option for this filter.
"""

import glob
import sys


def restrict(sources: list[str]) -> None:
    """Limit the in-process Mutmut configuration to the given source files."""
    from mutmut import configuration

    if not sources:
        raise ValueError("At least one planned source is required")
    load = configuration._load_config

    def scoped_config():
        config = load()
        # Mutmut matches with fnmatch: a literal bracket must not be a pattern.
        config.only_mutate = [glob.escape(source) for source in sources]
        return config

    configuration._load_config = scoped_config


if __name__ == "__main__":
    separator = sys.argv.index("--")
    restrict(sys.argv[1:separator])
    sys.argv = ["mutmut", *sys.argv[separator + 1 :]]
    # The `mutmut` console script never exposes this directory to consumer tests.
    del sys.path[0]
    from mutmut.__main__ import cli

    cli()
