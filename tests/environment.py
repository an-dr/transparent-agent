"""The environment of a test run: nothing of the developer's Git reaches it."""

import os


def isolated(folder):
    """For a temporary workspace: no inherited repository, and no configuration."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    # The temporary folder must not count as part of a repository around it.
    environment["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    return environment
