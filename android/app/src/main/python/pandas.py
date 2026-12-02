"""Minimal pandas stand-in for the Android build.

sherlock imports pandas at module top level, but only ever touches
``pandas.DataFrame`` inside the CSV-export path (sherlock.py), which this
app never calls. This stub imports cleanly and fails loudly if anything
actually tries to use it.
"""


class _Unavailable:
    def __init__(self, *args, **kwargs):
        raise RuntimeError(
            "pandas is not included in this build; DataFrame export is unavailable."
        )


DataFrame = _Unavailable


def __getattr__(name):
    raise ImportError(
        f"pandas is not included in this build; attempted to use pandas.{name}."
    )
