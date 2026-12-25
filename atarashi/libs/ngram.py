#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Copyright 2018 Aman Jain (amanjain5221@gmail.com)

SPDX-License-Identifier: GPL-2.0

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
import argparse
import bisect
from collections import defaultdict
import json
import os
from pathlib import Path

from tqdm import tqdm

from atarashi.libs.license_clustering import cluster_licenses
from atarashi.license.licenseLoader import LicenseLoader

__author__ = "Aman Jain"
__email__ = "amanjain5221@gmail.com"

NGRAM_RANGE = (2, 5, 6, 7, 8)
globalLicenseList = []


def find_ngrams(input_list, n):
  '''Zip ngrams of given length n from Input list'''
  return zip(*[input_list[i:] for i in range(n)])


def _safe_text(value):
  '''Convert license text cell to string, treating None/NaN as empty.'''
  if value is None or value != value:
    return ""
  return str(value)


def load_database(licenseList, verbose=0):
  '''
  Store the unique n-grams N=[2,5,6,7,8] for each license cluster

  :param licenseList: Processed License List path
  :return: Return uniqueNgrams array, license cluster array, licenses array
  '''
  if isinstance(licenseList, str):
    licenses = LicenseLoader.fetch_licenses(licenseList)
  else:
    licenses = licenseList

  if 'processed_text' not in licenses.columns:
    raise ValueError('The license list does not contain processed_text column.')

  uniqueNGrams = []

  cluster_arr = cluster_licenses(licenses, verbose)
  for cluster in cluster_arr:
    license_text = _safe_text(
      licenses[licenses['shortname'] == cluster[0]].iloc[0]['processed_text']
    )
    words = license_text.split()
    ngrams = []
    for x in NGRAM_RANGE:
      ngrams += list(find_ngrams(words, x))
    obj = {
      'shortname': cluster,  # add all shortnames
      'ngrams': ngrams
    }
    uniqueNGrams.append(obj)
  return uniqueNGrams, cluster_arr, licenses


def _build_ngram_owner_index(licenses, cluster_arr, ngram_range=NGRAM_RANGE):
  '''
  Map each n-gram tuple to the single cluster index that contains it, or -1 if
  the n-gram appears (as whole tokens or as a substring) in licenses belonging
  to more than one cluster.

  Matching substring boundaries aligns uniqueness filtering with
  ``NgramAgent.__Ngram_guess()``, which checks ``key in processedData``.

  :param licenses: pandas.DataFrame with 'shortname' and 'processed_text' columns
  :param cluster_arr: List of license shortname clusters
  :param ngram_range: Iterable of n-gram lengths to index
  :return: Dict mapping n-gram tuple -> unique cluster index (int) or -1
  '''
  shortname_to_cluster = {
    shortname: cluster_idx
    for cluster_idx, cluster in enumerate(cluster_arr)
    for shortname in cluster
  }

  cluster_word_lists = []
  ngram_owner = {}
  for shortname, text in zip(licenses['shortname'], licenses['processed_text']):
    cluster_idx = shortname_to_cluster.get(shortname)
    if cluster_idx is None:
      continue
    words = _safe_text(text).split()
    cluster_word_lists.append((cluster_idx, words))
    for n in ngram_range:
      for ngram in find_ngrams(words, n):
        prev_owner = ngram_owner.get(ngram)
        if prev_owner is None:
          ngram_owner[ngram] = cluster_idx
        elif prev_owner != cluster_idx:
          ngram_owner[ngram] = -1

  # Pass 2: eliminate token-unique n-grams that still appear as substrings
  # across word boundaries in another cluster (e.g. "mit license" in
  # "submit licenses").
  survivors_by_len = defaultdict(list)
  for ngram, owner in ngram_owner.items():
    if owner >= 0:
      survivors_by_len[len(ngram)].append((ngram, owner))

  # 2a) Bigrams (n == 2): index suffixes of left words -> sorted right words.
  if survivors_by_len.get(2):
    pair_owner = {}
    for cluster_idx, words in cluster_word_lists:
      for i in range(len(words) - 1):
        pair = (words[i], words[i + 1])
        prev = pair_owner.get(pair)
        if prev is None:
          pair_owner[pair] = cluster_idx
        elif prev != cluster_idx:
          pair_owner[pair] = -1

    suffix_rights = defaultdict(dict)
    for (left, right), owner in pair_owner.items():
      for start in range(len(left)):
        bucket = suffix_rights[left[start:]]
        prev = bucket.get(right)
        if prev is None:
          bucket[right] = owner
        elif prev != owner:
          bucket[right] = -1

    suffix_index = {}
    for suffix, rights_map in suffix_rights.items():
      items = sorted(rights_map.items())
      suffix_index[suffix] = ([k for k, _ in items], [v for _, v in items])

    for ngram, owner in survivors_by_len[2]:
      w0, w1 = ngram
      entry = suffix_index.get(w0)
      if not entry:
        continue
      rights, owners = entry
      pos = bisect.bisect_left(rights, w1)
      while pos < len(rights) and rights[pos].startswith(w1):
        if owners[pos] != owner:
          ngram_owner[ngram] = -1
          break
        pos += 1

  # 2b) Longer n-grams (n >= 3): interior tokens must match whole words exactly,
  # while the first word matches as a suffix and the last word as a prefix.
  long_lengths = [n for n in survivors_by_len if n >= 3]
  if long_lengths:
    candidate_interiors = {
      ngram[1:-1]
      for n in long_lengths
      for ngram, _ in survivors_by_len[n]
    }

    shared_interiors = defaultdict(set)
    for cluster_idx, words in cluster_word_lists:
      for n in long_lengths:
        for i in range(len(words) - n + 1):
          interior = tuple(words[i + 1:i + n - 1])
          if interior in candidate_interiors:
            shared_interiors[interior].add((cluster_idx, words[i], words[i + n - 1]))

    for n in long_lengths:
      for ngram, owner in survivors_by_len[n]:
        w0, w_last = ngram[0], ngram[-1]
        for other_cluster, left, right in shared_interiors.get(ngram[1:-1], ()):
          if other_cluster != owner and left.endswith(w0) and right.startswith(w_last):
            ngram_owner[ngram] = -1
            break

  return ngram_owner


def unique_ngrams(uniqueNGram):
  '''
  :param uniqueNGram: List of all ngrams of a cluster
  :return: List/ Array of n-grams that uniquely identify the license cluster
  '''
  matches = []
  seen = set()
  cluster_shortnames = set(uniqueNGram['shortname'])
  filtered = [x[1] for x in globalLicenseList if x[0] not in cluster_shortnames]
  for ngram in uniqueNGram['ngrams']:
    if ngram in seen:
      continue
    seen.add(ngram)
    find = ' '.join(ngram)
    # check with all license text except for licenses in cluster
    if not any(find in lic_text for lic_text in filtered):
      matches.append(find)
  return matches


def createNgrams(licenseList, ngramJsonLoc, threads=os.cpu_count(), verbose=0):
  '''
  Creates a Ngram_keywords.json in location specified by user that contains unique ngrams for each license cluster

  :param licenseList: Processed License List (CSV)
  :param ngramJsonLoc: Specify N-Gram Json File location
  :param threads: Kept for API compatibility with callers/CLI.
  :param verbose: Specify if verbose mode is on or not (Default is Off/ None)
  :return: Returns
    - n-gram json file location,
    - Array - matched_output (Licenses that has non-zero unique n-gram identifiers)
    - Array - no_keyword_matched (licenses with zero unique n-gram identifiers)
  '''
  global globalLicenseList
  uniqueNGrams, cluster_arr, licenses = load_database(licenseList, verbose)
  globalLicenseList = [
    (shortname, _safe_text(text))
    for shortname, text in zip(licenses['shortname'], licenses['processed_text'])
  ]
  ngram_owner = _build_ngram_owner_index(licenses, cluster_arr)

  no_keyword_matched = []
  matched_output = []
  ngram_keywords = []

  for idx, entry in enumerate(tqdm(uniqueNGrams,
                                   desc="Licenses processed",
                                   total=len(cluster_arr),
                                   unit="license")):
    seen = set()
    row = []
    for ngram in entry['ngrams']:
      if ngram not in seen and ngram_owner.get(ngram) == idx:
        seen.add(ngram)
        row.append(' '.join(ngram))

    matched_output.append([str(entry['shortname']), len(row)])
    if len(row) == 0:
      no_keyword_matched.append(entry['shortname'])

    ngram_keywords.append({
      'shortname': entry['shortname'],
      'ngrams': row
    })

  ngramJsonLoc = os.path.abspath(ngramJsonLoc)
  folder = os.path.dirname(ngramJsonLoc)

  Path(folder).mkdir(parents=True, exist_ok=True)
  with open(ngramJsonLoc, 'w', encoding='utf-8') as myfile:
    myfile.write(json.dumps(ngram_keywords))
  return ngramJsonLoc, matched_output, no_keyword_matched


if __name__ == '__main__':
  parser = argparse.ArgumentParser()
  parser.add_argument("processedLicenseList", help="Specify the processed license list file")
  parser.add_argument("ngramJson", help="Specify the location to store "
                                        "NGRAM JSON")
  parser.add_argument("-t", "--threads", required=False, default=os.cpu_count(),
                      type=int,
                      help="No of threads to use for download. Default: CPU count")
  parser.add_argument("-v", "--verbose", help="increase output verbosity",
                      action="count", default=0)
  args = parser.parse_args()

  licenseList = args.processedLicenseList
  threads = args.threads
  ngramJsonLoc = args.ngramJson
  verbose = args.verbose

  _, matched_output, no_keyword_matched = createNgrams(
    licenseList, ngramJsonLoc, threads, verbose=verbose
  )
  if verbose > 0:
    print(matched_output)
    print("licenses with no unique keywords")
    print(no_keyword_matched)

'''
Steps:
1. Get all licenses (processed)
2. Make ngrams of it and store somewhere
3. Now check all the ngrams of each license
4. store the unique ngrams in a file (maybe csv or any file)

'''
