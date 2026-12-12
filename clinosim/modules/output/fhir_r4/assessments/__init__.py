"""FHIR R4 builders for the US health status assessments.

Each module in this package builds one family of resources: ``screening.py``
(social needs, depression, exercise and disability questionnaires with their
``QuestionnaireResponse``) and ``pregnancy.py`` (pregnancy status and intention).
``data.py`` reads their rates and codes from
``../reference_data/health-assessments.yaml``.

Namespace stub: the public surface is each sibling module's own exports. The
empty ``__all__`` is intentional.
"""

from __future__ import annotations

__all__: list[str] = []
