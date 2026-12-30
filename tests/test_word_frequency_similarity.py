# SPDX-License-Identifier: GPL-2.0

import os
import tempfile
import unittest

import pandas as pd

from atarashi.agents.wordFrequencySimilarity import WordFrequencySimilarity


class WordFrequencyScoreTest(unittest.TestCase):
    """The reported score has to say how much of the text the license covers."""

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
                    "to any person obtaining a copy of this software and associated "
                    "documentation files to deal in the software without restriction",
                },
                {
                    "shortname": "Apache-2.0",
                    "processed_text": "licensed under the apache license version two "
                    "you may not use this file except in compliance with the license "
                    "you may obtain a copy of the license at apache org licenses",
                },
            ]
        )
        return WordFrequencySimilarity(licenses).scan(path)[0]

    def test_a_close_match_is_not_reported_as_a_perfect_one(self):
        result = self.scan(
            "# permission is hereby granted free of charge to any person obtaining\n"
            "# a copy of this software and associated documentation files\n"
        )

        self.assertEqual("MIT", result["shortname"])
        self.assertLess(result["sim_score"], 1)
        self.assertGreater(result["sim_score"], 0)

    def test_a_poor_match_scores_low(self):
        result = self.scan("# nothing here looks like a license at all\n")

        self.assertLess(result["sim_score"], 0.5)


if __name__ == "__main__":
    unittest.main()
