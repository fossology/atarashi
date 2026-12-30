# SPDX-License-Identifier: GPL-2.0

import os
import tempfile
import unittest

import pandas as pd

from atarashi.agents.dameruLevenDist import DameruLevenDist


class DameruLevenDistScoreTest(unittest.TestCase):
    """The reported score has to say how close the match really is."""

    def scan(self, text):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "sample.py")
        with open(path, "w", encoding="utf-8") as sample:
            sample.write(text)

        licenses = pd.DataFrame(
            [
                {
                    "shortname": "MIT",
                    "processed_text": "permission is hereby granted free of charge "
                    "to any person obtaining a copy of this software",
                },
                {
                    "shortname": "Apache-2.0",
                    "processed_text": "licensed under the apache license version 2.0 "
                    "you may not use this file except in compliance with the license",
                },
            ]
        )
        return DameruLevenDist(licenses).scan(path)[0]

    def test_a_close_match_is_not_reported_as_a_perfect_one(self):
        result = self.scan("# permission is hereby granted, free of charge, to any person\n")

        self.assertEqual("MIT", result["shortname"])
        self.assertLess(result["sim_score"], 1)
        self.assertGreater(result["sim_score"], 0)

    def test_a_poor_match_scores_low(self):
        result = self.scan("# this file has nothing to do with any license at all\n")

        self.assertLess(result["sim_score"], 0.5)


if __name__ == "__main__":
    unittest.main()
