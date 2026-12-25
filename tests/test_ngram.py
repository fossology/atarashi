#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SPDX-FileCopyrightText: 2026 FOSSology contributors
SPDX-License-Identifier: GPL-2.0-only

This program is free software; you can redistribute it and/or
modify it under the terms of the GNU General Public License
version 2 as published by the Free Software Foundation.
This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License along
with this program; if not, write to the Free Software Foundation, Inc.,
51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

import pandas as pd

from atarashi.libs import ngram


class TestCreateNgrams(unittest.TestCase):

  def test_no_shortname_scrambling_with_skewed_lengths(self):
    df = pd.DataFrame([
      {
        'shortname': 'LIC-HUGE-A',
        'processed_text': ' '.join(f'alpha{i}' for i in range(6000)),
      },
      {
        'shortname': 'LIC-TINY-B',
        'processed_text': 'beta0 beta1 beta2 beta3 beta4 beta5 beta6 beta7',
      },
      {
        'shortname': 'LIC-HUGE-C',
        'processed_text': ' '.join(f'gamma{i}' for i in range(6000)),
      },
      {
        'shortname': 'LIC-TINY-D',
        'processed_text': 'delta0 delta1 delta2 delta3 delta4 delta5 delta6 delta7',
      },
    ])
    text_by_shortname = dict(zip(df['shortname'], df['processed_text']))

    with tempfile.TemporaryDirectory() as tmp:
      out_path = os.path.join(tmp, 'Ngram_keywords.json')
      ngram.createNgrams(df, out_path, threads=4)
      with open(out_path, encoding='utf-8') as f:
        result = json.load(f)

    self.assertEqual(len(result), 4)
    for entry in result:
      shortname = entry['shortname'][0]
      own_text = text_by_shortname[shortname]
      self.assertTrue(entry['ngrams'], f'{shortname} should have unique n-grams')
      for phrase in entry['ngrams']:
        self.assertIn(
          phrase,
          own_text,
          f'n-gram {phrase!r} does not belong to {shortname}',
        )

  def test_filters_shared_ngrams_across_clusters_and_deduplicates(self):
    shared = 'permission is hereby granted free of charge to any person'
    df = pd.DataFrame([
      {
        'shortname': 'ALPHA-1.0',
        'processed_text': f'{shared} alphaunique token alphaunique token',
      },
      {
        'shortname': 'BETA-1.0',
        'processed_text': f'{shared} betaunique token betaunique token',
      },
    ])

    with tempfile.TemporaryDirectory() as tmp:
      out_path = os.path.join(tmp, 'nested', 'dir', 'Ngram_keywords.json')
      _, matched, empty = ngram.createNgrams(df, out_path, threads=2)
      with open(out_path, encoding='utf-8') as f:
        result = json.load(f)

    self.assertEqual(empty, [])
    self.assertEqual(len(matched), 2)

    by_name = {entry['shortname'][0]: entry['ngrams'] for entry in result}
    self.assertNotIn('permission is', by_name['ALPHA-1.0'])
    self.assertNotIn('permission is', by_name['BETA-1.0'])
    self.assertNotIn('permission is hereby granted free', by_name['ALPHA-1.0'])
    self.assertIn('alphaunique token', by_name['ALPHA-1.0'])
    self.assertIn('betaunique token', by_name['BETA-1.0'])
    # Repeated phrases within the same license should appear only once.
    self.assertEqual(by_name['ALPHA-1.0'].count('alphaunique token'), 1)

  def test_preserves_ngrams_shared_within_same_cluster(self):
    # Two licenses sharing root prefix and > 0.97 cosine similarity are clustered together.
    base_words = [f'clause{i}' for i in range(60)]
    df = pd.DataFrame([
      {
        'shortname': 'FOOLIC-1.0-only',
        'processed_text': ' '.join(base_words + ['onlysuffix']),
      },
      {
        'shortname': 'FOOLIC-1.0-or-later',
        'processed_text': ' '.join(base_words + ['latersuffix']),
      },
      {
        'shortname': 'OTHER-1.0',
        'processed_text': 'completely unrelated third license wording here today',
      },
    ])

    with tempfile.TemporaryDirectory() as tmp:
      out_path = os.path.join(tmp, 'Ngram_keywords.json')
      ngram.createNgrams(df, out_path, threads=2)
      with open(out_path, encoding='utf-8') as f:
        result = json.load(f)

    foolic_entries = [
      e for e in result if 'FOOLIC-1.0-only' in e['shortname']
    ]
    self.assertEqual(len(foolic_entries), 1)
    self.assertIn('FOOLIC-1.0-or-later', foolic_entries[0]['shortname'])
    self.assertIn('clause0 clause1', foolic_entries[0]['ngrams'])

  def test_deterministic_output_and_empty_text_handling(self):
    df = pd.DataFrame([
      {'shortname': 'EMPTY-1.0', 'processed_text': ''},
      {'shortname': 'NULL-1.0', 'processed_text': None},
      {'shortname': 'VALID-1.0', 'processed_text': 'unique valid license body text here'},
    ])

    with tempfile.TemporaryDirectory() as tmp:
      out1 = os.path.join(tmp, 'run1.json')
      out2 = os.path.join(tmp, 'run2.json')
      _, _, empty1 = ngram.createNgrams(df, out1, threads=1)
      _, _, empty2 = ngram.createNgrams(df, out2, threads=4)
      with open(out1, encoding='utf-8') as f1, open(out2, encoding='utf-8') as f2:
        self.assertEqual(f1.read(), f2.read())
      self.assertEqual(empty1, empty2)
      self.assertEqual(len(empty1), 2)

  def test_missing_processed_text_column_raises(self):
    df = pd.DataFrame([{'shortname': 'MIT', 'text': 'mit text'}])
    with self.assertRaises(ValueError):
      ngram.load_database(df)

  def test_unique_ngrams_respects_global_license_list(self):
    previous = ngram.globalLicenseList
    try:
      ngram.globalLicenseList = [
        ('A', 'shared phrase uniquealpha words'),
        ('B', 'shared phrase uniquebeta words'),
      ]
      entry = {
        'shortname': ['A'],
        'ngrams': [('shared', 'phrase'), ('uniquealpha', 'words'), ('uniquealpha', 'words')],
      }
      self.assertEqual(ngram.unique_ngrams(entry), ['uniquealpha words'])
    finally:
      ngram.globalLicenseList = previous

  def test_filters_cross_cluster_substring_matches(self):
    # Matches NgramAgent.__Ngram_guess(), which checks `key in processedData`.
    df = pd.DataFrame([
      {
        'shortname': 'MIT-STYLE',
        'processed_text': 'mit license permission granted one two three end',
      },
      {
        'shortname': 'OTHER-STYLE',
        'processed_text': 'please submit licenses permission granted one two three ending',
      },
    ])

    with tempfile.TemporaryDirectory() as tmp:
      out_path = os.path.join(tmp, 'Ngram_keywords.json')
      ngram.createNgrams(df, out_path, threads=2)
      with open(out_path, encoding='utf-8') as f:
        result = json.load(f)

    by_name = {entry['shortname'][0]: entry['ngrams'] for entry in result}
    # n=2 boundary substring: "mit license" is inside "submit licenses".
    self.assertNotIn('mit license', by_name['MIT-STYLE'])
    # n=5 boundary substring: "granted one two three end" is inside "granted one two three ending".
    self.assertNotIn('granted one two three end', by_name['MIT-STYLE'])
    # Truly unique phrases remain.
    self.assertIn('license permission', by_name['MIT-STYLE'])
    self.assertIn('please submit', by_name['OTHER-STYLE'])

  def test_matches_brute_force_unique_ngrams(self):
    df = pd.DataFrame([
      {
        'shortname': 'LIC-1',
        'processed_text': 'mit license foo bar baz qux quux alpha',
      },
      {
        'shortname': 'LIC-2',
        'processed_text': 'submit licenses foo bar baz qux quux beta gamma',
      },
      {
        'shortname': 'LIC-3',
        'processed_text': 'admit licensed copy of the bar baz qux quux delta',
      },
    ])

    with tempfile.TemporaryDirectory() as tmp:
      out_path = os.path.join(tmp, 'Ngram_keywords.json')
      ngram.createNgrams(df, out_path, threads=2)
      with open(out_path, encoding='utf-8') as f:
        result = json.load(f)

    # Compare createNgrams() directly against brute-force unique_ngrams().
    unique_inputs, _, _ = ngram.load_database(df)
    expected = {
      entry['shortname'][0]: ngram.unique_ngrams(entry)
      for entry in unique_inputs
    }
    actual = {entry['shortname'][0]: entry['ngrams'] for entry in result}
    self.assertEqual(actual, expected)

  def test_cli_verbose_runs_without_name_error(self):
    df = pd.DataFrame([
      {'shortname': 'CLI-A', 'processed_text': 'alpha one two three four five six'},
      {'shortname': 'CLI-B', 'processed_text': 'beta one two three four five six'},
    ])

    with tempfile.TemporaryDirectory() as tmp:
      csv_path = os.path.join(tmp, 'processed.csv')
      json_path = os.path.join(tmp, 'ngrams.json')
      df.to_csv(csv_path, index=False)

      repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
      env = os.environ.copy()
      env['PYTHONPATH'] = repo_root
      proc = subprocess.run(
        [sys.executable, '-m', 'atarashi.libs.ngram', csv_path, json_path, '-v'],
        capture_output=True,
        text=True,
        env=env,
        check=False,
      )
      self.assertEqual(proc.returncode, 0, msg=proc.stderr)
      self.assertIn('licenses with no unique keywords', proc.stdout)
      self.assertTrue(os.path.isfile(json_path))


if __name__ == '__main__':
  unittest.main()
