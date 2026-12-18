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
  the n-gram appears in licenses belonging to more than one cluster.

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
  ngram_owner = {}
  for shortname, text in zip(licenses['shortname'], licenses['processed_text']):
    cluster_idx = shortname_to_cluster.get(shortname)
    if cluster_idx is None:
      continue
    words = _safe_text(text).split()
    for n in ngram_range:
      for ngram in find_ngrams(words, n):
        prev_owner = ngram_owner.get(ngram)
        if prev_owner is None:
          ngram_owner[ngram] = cluster_idx
        elif prev_owner != cluster_idx:
          ngram_owner[ngram] = -1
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
