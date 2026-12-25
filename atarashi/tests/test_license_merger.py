import pandas as pd

from atarashi.license.license_merger import license_merger


def test_license_merger_preserves_unmatched_fossology_licenses(tmp_path):
    fossology_csv = tmp_path / "fossology_licenses.csv"
    spdx_csv = tmp_path / "spdx_licenses.csv"

    pd.DataFrame([
        {
            "shortname": "MIT",
            "fullname": "MIT License",
            "text": "MIT text",
            "url": "https://opensource.org/licenses/MIT",
        },
        {
            "shortname": "Custom-FOSS",
            "fullname": "Custom FOSSology License",
            "text": "Custom license body",
            "url": "https://example.org/custom",
        },
    ]).to_csv(fossology_csv, index=False)

    pd.DataFrame([
        {
            "shortname": "MIT",
            "fullname": "MIT License",
            "text": "MIT text",
            "license_header": "",
            "url": "https://spdx.org/licenses/MIT.html",
            "deprecated": False,
            "osi_approved": True,
        },
    ]).to_csv(spdx_csv, index=False)

    out_path = license_merger(str(fossology_csv), str(spdx_csv), verbose=0)
    merged = pd.read_csv(out_path)

    assert "0" not in merged.columns
    assert set(merged["shortname"]) == {"MIT", "Custom-FOSS"}
    row = merged[merged["shortname"] == "Custom-FOSS"].iloc[0]
    assert row["fullname"] == "Custom FOSSology License"
    assert row["text"] == "Custom license body"
    assert row["url"] == "https://example.org/custom"
    assert bool(row["deprecated"]) is False
