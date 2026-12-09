"""Exception type for every expected build failure."""


class BuildError(Exception):
    """A build step failed; the message names the missing or bad thing."""
