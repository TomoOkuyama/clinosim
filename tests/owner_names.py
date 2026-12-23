"""The owners' names of codes, read at run time from the files the user fetched (never written in a test).

A test that checks the name shown next to a code reads the expected name here, from the owner's file itself through
:mod:`clinosim.codes.upstream` (not through the code under test), so the repository holds no owner text. Mark the test
``@pytest.mark.needs_fetched(<source id>)`` with the source it reads: it is skipped with a reason when the file is not
installed and fails in CI.
"""

from __future__ import annotations

import json
from functools import cache

from clinosim.codes import fetched, icd10_text, upstream

MHLW = icd10_text.MHLW_SOURCE
WHO = icd10_text.WHO_SOURCE
SSK = "ssk-medical-procedures"


def mhlw_name(code: str) -> str:
    """The Japanese ICD-10 name of ``code`` (``I50.9``) in the Ministry's basic classification table."""
    column = str(upstream.manifest_entry(MHLW).text_column)
    return str(upstream.table(MHLW, keys={code})[code][column])


@cache
def _who_titles() -> dict[str, str]:
    path = fetched.content_dir(WHO, icd10_text.WHO_PACKAGE) / icd10_text.WHO_FILE
    concepts = json.loads(path.read_text(encoding="utf-8"))["concept"]
    return {str(c["code"]): str(c["display"]) for c in concepts if c.get("display")}


def who_title(code: str) -> str:
    """The English title of ``code`` (``I50.9``) in the WHO ICD-10 package."""
    return _who_titles()[code]


def ssk_name(row_id: str) -> str:
    """The name of the row ``row_id`` (診療行為コード, nine digits) of the procedure master, as the master writes it."""
    return str(upstream.table(SSK, keys={row_id})[row_id]["name"]).strip()
