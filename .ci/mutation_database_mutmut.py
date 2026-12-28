"""Run Mutmut with nothing shared between mutants, for a campaign with a database.

By default Mutmut forks each mutant from a process that already ran the tests:
connections opened there are inherited, and closed when the database is reset
for the mutant. Its tests would then fail whatever the mutation does. Here each
mutant imports the project itself. The consumer configuration stays untouched,
and Mutmut offers no command-line option for this.
"""

import sys


def isolate() -> None:
    from mutmut import configuration

    load = configuration._load_config

    def isolated_config():
        config = load()
        config.process_isolation = configuration.ProcessIsolation.FORKSERVER
        config.forkserver_warmup = configuration.ForkServerWarmup.NONE
        return config

    configuration._load_config = isolated_config


if __name__ == "__main__":
    isolate()
    sys.argv[0] = "mutmut"
    # The `mutmut` console script never exposes this directory to consumer tests.
    del sys.path[0]
    from mutmut.__main__ import cli

    cli()
