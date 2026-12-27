"""Standalone observer in a disposable fixture. Record unittest assertion calls per method."""

import functools
import json
import os
import sys
import unittest
from collections import Counter
from pathlib import Path


def main():
    counts = Counter()

    def observed(method):
        @functools.wraps(method)
        def call(self, *args, **kwargs):
            value = method(self, *args, **kwargs)
            counts[self._testMethodName] += 1
            return value
        return call

    for name in dir(unittest.TestCase):
        method = getattr(unittest.TestCase, name)
        if name.startswith("assert") and callable(method):
            setattr(unittest.TestCase, name, observed(method))
    sys.path.insert(0, os.getcwd())
    result = unittest.main(module=None, exit=False).result
    with Path(__file__).with_name("counts-python.json").open("x", encoding="utf-8") as stream:
        json.dump(counts, stream)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
