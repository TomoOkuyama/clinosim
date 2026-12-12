"""Marks the original order as discontinued when a treatment modification stops a drug: the stop
marker order exists, but the original medication order stayed in the placed state until discharge,
so the FHIR MedicationRequest showed it as still active. It ends such orders in the generated data.

Treatment-modification stop enricher (Issue #1346).

Antibiotic stewardship & other treatment-modification archetypes in
disease YAMLs declare ``treatment_modifications.day_N.stop: [DrugName]``
blocks. ``simulator/daily_loop`` emits these as a stand-alone
``Order(order_type=MEDICATION, display_name="DISCONTINUE: DrugName")``
so the downstream MAR builder can filter phantom administrations
(see ``medication_pipeline._generate_mar_entries``). What was missing is the counterpart on the
ORIGINAL ``Cefazolin`` (or Metformin, or …) order — its ``status``
remained ``PLACED`` through discharge, so FHIR ``MedicationRequest``
rendered the original antibiotic as still-active even after the
DISCONTINUE marker fired on Day 3. Random-sample review of a
cellulitis admission (Issue #1346) flagged 4-antibiotic stacking
(Cefazolin + Meropenem + Vancomycin + Pip/Tazo) with no visible
stewardship — the escalation drugs were added but the original was
never marked stopped.

This enricher runs POST_ENCOUNTER (after the daily loop completes,
before FHIR emit). It walks ``record.orders`` for ``DISCONTINUE: X``
markers and flips the original matching X order's status to
``STOPPED``. Byte-preserving to per-day MAR generation because those
runs finished BEFORE this enricher fires — the flipped status only
propagates into the encounter-final ``MedicationRequest`` emit, not
into the day-loop's per-order MAR iteration.

Match strategy (Issue #4195): the medication course view read in time
order (``medication_course.medication_courses_in_time_order``). A marker
ends the course of its drug running at the marker's time, so it stops
every placed order of the drug dated strictly before it, wherever the order
is listed (the VTE prophylaxis order the POST_ENCOUNTER prophylaxis enricher
appends after the day loop's markers is still stopped by a later bleed
hold), and leaves an order of the drug placed at the marker's time or later
running as a new course (oral vancomycin started for C. difficile when the
intravenous vancomycin is held). Two references are the same drug when
``clinosim.codes.drugs.same_drug`` holds (``drug_key``): an order emitted
as ``"Cefazolin 2g"`` matches the ``DISCONTINUE: Cefazolin`` marker, and
``"Insulin glargine"`` does not match ``DISCONTINUE: Insulin aspart``.

Determinism: RNG-free. Reads/mutates only ``record.orders``.
"""

from __future__ import annotations

from datetime import datetime

from clinosim.codes.drugs import drug_key
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules.order.medication_course import medication_courses_in_time_order
from clinosim.modules.order.stop_marker import (
    STOP_REASON_RENAL_DOSE_CHANGE,
    is_stop_marker,
    is_stop_marker_lenient,
    is_stop_order_id_lenient,
    stop_order,
    stopped_drug,
)
from clinosim.types.encounter import OrderStatus, OrderType
from clinosim.types.enricher import EnricherContext

# Clinical-course archetype token localization was moved to
# ``clinosim/locale/shared/narrative_archetypes.yaml``.
# The daily_loop DISCONTINUE marker's clinical_intent field encodes the
# archetype (``treatment_resistant`` / ``gradual_deterioration`` / …)
# and ``_log_treatment_change`` propagates it into the safety-skip
# ``active_conflict_ja`` field the template ``switch`` renderer reads.


def _localize_archetype(archetype: str, lang: str) -> str:
    """Resolve a clinical-course archetype slug to its localized display.

    Language-agnostic: ``lang`` is a direct YAML lookup key (via
    ``resolve_localized_display``), so adding a new locale is a
    data-only change — no branch here needs editing. Fallback chain:
    entry[lang] → entry["en"] → humanised slug.
    """
    if not archetype:
        return ""
    key = str(archetype).strip().lower()
    from clinosim.locale.loader import load_narrative_archetypes, resolve_localized_display

    return resolve_localized_display(
        load_narrative_archetypes().get(key, {}),
        lang,
        fallback=key.replace("_", " "),
    )


def enrich_discontinue_flip(ctx: EnricherContext) -> None:
    """POST_ENCOUNTER enricher — Issue #1346.

    For each patient record in ``ctx.records``, collect the drug names
    referenced by any ``DISCONTINUE: X`` MEDICATION order (identified by
    the ``MED_STOP_ORDER_ID_MARKER`` in the order_id) and flip to STOPPED
    every placed order of X whose course a marker ends: the orders of X
    placed strictly before the marker (Issue #4195, see the module
    docstring).

    Idempotent: an already-STOPPED order is skipped. Byte-preserving to
    per-day MAR generation which completed before this enricher runs.
    """
    for record in ctx.records:
        orders = getattr(record, "orders", None) or []
        # Collect drug names to stop AND the day on which each stop
        # marker was placed. Day comes from the marker order's
        # `ordered_datetime` minus the encounter admission — surfaced
        # for narrative Rule 2 "deescalate" cadence via
        # `SafetySkipEntry.stopped_on_day`.
        # Key: normalized drug key → (raw drug display, stop_day)
        stop_drug_info: dict[str, tuple[str, int | None]] = {}
        # Issue #1416: production CIFPatientRecord uses `record.encounters`
        # (list); the POST_ENCOUNTER contract passes exactly one encounter
        # per record. Pre-#1416 read `record.encounter` (singular) which
        # was `None` on production data → `encounter_id=""` on skip_log
        # entries (breaking the `_build_safety_skips` filter that matches
        # entry.encounter_id == encounter.id) AND `stop_day=None` (breaking
        # the START-D<day>- match in `_find_replacement_agent`). Try
        # `encounter` singular first (hand-authored test fixtures), then
        # fall through to `encounters[0]` (production).
        encounter = getattr(record, "encounter", None)
        if encounter is None:
            encs = getattr(record, "encounters", None) or []
            if encs:
                encounter = encs[0]
        adm_dt = getattr(encounter, "admission_datetime", None) if encounter else None
        # Issue #4316: the orders a renal dose change replaced. Their stop is a
        # change of regimen, not of treatment: they are stopped but not logged,
        # and the change's marker does not stand for a later stop of the drug.
        dose_changed = {
            getattr(o, "stops_order_id", "")
            for o in orders
            if getattr(o, "stop_reason", "") == STOP_REASON_RENAL_DOSE_CHANGE
        }
        for o in orders:
            if getattr(o, "order_type", None) != OrderType.MEDICATION:
                continue
            if not is_stop_order_id_lenient(o):
                continue
            display = str(getattr(o, "display_name", "") or "")
            if not is_stop_marker(display):
                continue
            renal_change = getattr(o, "stop_reason", "") == STOP_REASON_RENAL_DOSE_CHANGE
            # Strip the marker prefix and take the drug name.
            drug = stopped_drug(display)
            count("stop_marker.discontinue_flip.marker_seen")
            key = drug_key(drug)
            if not key:
                continue
            stop_day: int | None = None
            ord_dt = getattr(o, "ordered_datetime", None) or getattr(o, "order_datetime", None)
            if adm_dt is not None and ord_dt is not None:
                try:
                    delta = ord_dt - adm_dt
                    stop_day = max(0, int(delta.total_seconds() // 86400) + 1)
                except (AttributeError, TypeError):
                    stop_day = None
            if renal_change and key in stop_drug_info:
                continue
            stop_drug_info[key] = (drug, stop_day)
        if not stop_drug_info:
            continue
        courses = medication_courses_in_time_order(orders)
        ended = {id(o) for course in courses if course.stop is not None for o in course.orders}
        # Issue #4353: the reason of the marker that ends each course.
        reason_of = _marker_reasons_by_course_end(orders)
        stop_reason = {
            id(o): reason_of.get((course.drug_id, course.stop), "")
            for course in courses
            if course.stop is not None
            for o in course.orders
        }
        # Flip original matching orders to STOPPED and log the
        # treatment-change event for narrative surface (Issue #1403,
        # semantics revised in #1413).
        # Issue #1413 (S114): S114 verify of US p=10000 s=357 flagged
        # all 165 US + 277 JP stop events as `event_type="deescalate"`
        # even though all 17 existing YAML `treatment_modifications.
        # day_N.stop` blocks are actually ESCALATIONS (Cefazolin →
        # Meropenem+Vancomycin for cellulitis worsening;
        # Ampicillin/Sulbactam → Meropenem for aspiration pneumonia
        # deterioration; Pip/Tazo → Meropenem+Vancomycin for sepsis
        # rescue; Ceftriaxone → Meropenem for UTI worsening). The
        # pre-#1413 default of `"deescalate"` mislabeled 100 % of
        # these switches. This block now emits `"switch"` (neutral —
        # "X was discontinued on day N; Y started") by default. A
        # future change with an explicit `stewardship_action: "de_escalate"`
        # YAML flag or a spectrum-comparison verdict may upgrade the
        # event_type to `"deescalate"` on a case-by-case basis.
        patient = getattr(record, "patient", None)
        encounter_id = getattr(encounter, "encounter_id", "") if encounter else ""
        logged_keys: set[str] = set()
        for o in orders:
            if getattr(o, "order_type", None) != OrderType.MEDICATION:
                continue
            if is_stop_order_id_lenient(o):
                continue  # the DISCONTINUE order itself — already stopped
            if getattr(o, "status", None) == OrderStatus.STOPPED:
                continue  # idempotent
            display = str(getattr(o, "display_name", "") or "")
            if is_stop_marker(display):
                count("stop_marker.discontinue_flip.marker_skipped")
                continue
            if id(o) not in ended:
                continue
            key = drug_key(getattr(o, "drug_id", "") or display)
            if key in stop_drug_info:
                # Direct attribute set — the CIF is mutable and this only
                # runs POST_ENCOUNTER (after per-day MAR generation).
                _stop_flipped_order(o, stop_reason.get(id(o), ""))
                # Log once per stopped drug (avoid duplicate skip_log
                # entries when the same drug had multiple parallel
                # orders — clinically all-stop, one narrative bullet).
                changed = getattr(o, "order_id", "") in dose_changed
                count("stop_marker.discontinue_flip.renal_dose_change_not_logged", when=changed)
                if (
                    patient is not None
                    and not changed
                    and key not in logged_keys
                    and not _stop_already_stated(patient, encounter_id, key)
                ):
                    _marker_drug, stop_day = stop_drug_info[key]
                    replacement = _find_replacement_agent(orders, key, stop_day)
                    # Extract archetype from the marker's clinical_intent
                    # for a more informative `active_conflict` than the
                    # pre-#1413 hardcoded "antibiotic stewardship".
                    marker_intent = _marker_clinical_intent(orders, key)
                    # Prefer the ORIGINAL order's display (with dose) over
                    # the DISCONTINUE marker's bare drug name — narrative
                    # cites the drug + dose for clinical specificity
                    # ("Cefazolin 2g" > "Cefazolin").
                    # fall through to
                    # ``localize_drug_name_for_country`` when the order carries no
                    # explicit ``display_name_ja`` (most treatment_
                    # modifications entries don't). Pre-fix
                    # "Ampicillin/Sulbactam" / "Ceftriaxone" leaked as
                    # the raw English display in the JA plan-section
                    # narratives. Uses the same shared narrative display
                    # dict (`load_narrative_display_dict`) the FHIR emit path uses.
                    _ja_display = getattr(o, "display_name_ja", "") or ""
                    if not _ja_display:
                        try:
                            from clinosim.locale.free_text import localize_drug_name_for_country

                            _ja_display = localize_drug_name_for_country(display, "JP") or display
                        except Exception:  # noqa: BLE001 — never fail the enricher on i18n
                            _ja_display = display
                    _log_treatment_change(
                        patient,
                        encounter_id=encounter_id,
                        stopped_drug=display,
                        stopped_drug_ja=_ja_display,
                        replacement_agent=replacement,
                        stop_day=stop_day,
                        clinical_intent=marker_intent,
                        timestamp=getattr(o, "ordered_datetime", None) or adm_dt,
                    )
                    logged_keys.add(key)


def _stop_flipped_order(order, reason: str) -> None:
    """Stop an order a marker's course ends, with the marker's reason (Issue #4353).

    A one-time dose (a loading dose, a bolus) was given and ended before the
    marker: it ran its course, so it is not stopped (the rule
    ``supersede.drop_doses_after_stop`` cuts doses by) and its request is
    completed. A marker without a reason (a hand-built record) stops the order
    without one.
    """
    one_time = bool(getattr(order, "single_dose", False))
    count("stop_marker.discontinue_flip.one_time_dose_kept", when=one_time)
    if one_time:
        return
    count("stop_marker.discontinue_flip.reason_recorded", when=bool(reason))
    if reason:
        stop_order(order, stop_reason=reason)
    else:
        order.status = OrderStatus.STOPPED


def _marker_reasons_by_course_end(orders) -> dict[tuple[str, datetime], str]:
    """``{(drug key, marker time): stop_reason}`` of the stay's stop markers, the
    key a ``MedicationCourse`` that a marker ended carries (``drug_id``,
    ``stop``); the first marker of a drug and time wins (Issue #4353)."""
    reasons: dict[tuple[str, datetime], str] = {}
    for o in orders:
        when = getattr(o, "ordered_datetime", None)
        if getattr(o, "order_type", None) != OrderType.MEDICATION or when is None or not is_stop_marker_lenient(o):
            continue
        reasons.setdefault((drug_key(stopped_drug(o)), when), str(getattr(o, "stop_reason", "") or ""))
    return reasons


def _stop_already_stated(patient, encounter_id: str, stopped_key: str) -> bool:
    """True when the stay's safety log already states the stop of this drug with
    its own reason (Issue #3960: the NSAID a therapeutic anticoagulant stopped),
    so the generic "treatment plan change" line is not added beside it."""
    return any(
        getattr(e, "encounter_id", "") == encounter_id
        and getattr(e, "event_type", "") == "switch"
        and drug_key(str(getattr(e, "candidate_drug", "") or "")) == stopped_key
        and getattr(getattr(e, "verdict", None), "rule_id", "") != "treatment-modification-switch"
        for e in getattr(patient, "safety_skip_log", None) or []
    )


def _find_replacement_agent(orders, stopped_key: str, stop_day: int | None) -> str | None:
    """Pick the replacement agent that came from the SAME
    ``treatment_modifications.day_N`` YAML block as the STOP marker.

    Issue #1416 (S114 verify-2) fix: the pre-#1416 heuristic scanned
    every non-DISCONTINUE MEDICATION order in the encounter and
    returned the first drug that differed from the stopped one.
    Production data showed this picked IV fluid orders 100 % of the
    time on JP (343/343) and 9 % on US (16/170) — supportive-care MED
    orders (IV fluids, vasopressors, etc.) are emitted BEFORE the
    replacement antibiotic in the order list, so they always won the
    "first non-matching MED order" race.

    Fix: use the ``daily_loop``-authored order-id convention to
    identify only the START orders paired with THIS stop event. STOP
    orders are ``ORD-{encounter_id}-STOP-D{day}-{idx}-{drug8}``; START
    orders from the same treatment_modifications block are
    ``ORD-{encounter_id}-START-D{day}-{drug8}``. Filtering to
    ``-START-D{stop_day}-`` gives us exactly the drugs from
    ``treatment_modifications.day_{stop_day}.start`` — no supportive
    care, no unrelated home meds.

    When ``stop_day`` is None (timestamp arithmetic failed), fall
    through to the pre-#1416 first-non-matching-MED heuristic as a
    best-effort fallback. Returns None when neither path finds a
    replacement (narrative Rule 2 ``switch`` cadence then renders
    "X was discontinued (context)" without a ``; Y started`` clause).
    """
    # Preferred path: match by START order-id convention scoped to the
    # SAME day as the STOP marker. Multi-drug start blocks (e.g.
    # cellulitis "stop Cefazolin; start Meropenem + Vancomycin +
    # Clindamycin") return the FIRST start drug — narrative renders
    # one drug per switch bullet; the other start drugs already surface
    # via `active_medications_today` in the LLM prompt payload.
    #
    # When stop_day is known (production path):
    #   - a START-D<day>- match ⇒ return that drug.
    #   - no START-D<day>- match ⇒ return None. The disease YAML had
    #     no `start:` entry for this stop (e.g. cerebral_infarction
    #     antithrombotic HOLD for hemorrhagic-transformation without a
    #     replacement). Narrative Rule 2 `switch` cadence then renders
    #     "X was discontinued on day N (context)" without a
    #     "; Y started" clause. Do NOT fall through to the greedy
    #     first-non-matching-MED heuristic — that would pick unrelated
    #     supportive-care orders (IV fluid, vasopressor, home meds).
    if stop_day is not None:
        # daily_loop's `day` is 0-indexed while my stop_day is 1-indexed
        # (see enrich_discontinue_flip: `stop_day = max(0,
        # int(delta.total_seconds() // 86400) + 1)`). Try both to be
        # robust across the boundary.
        candidate_prefixes = (
            f"-START-D{int(stop_day) - 1}-",  # daily_loop 0-indexed match
            f"-START-D{int(stop_day)}-",  # 1-indexed match (defensive)
        )
        for o in orders:
            if getattr(o, "order_type", None) != OrderType.MEDICATION:
                continue
            if getattr(o, "status", None) == OrderStatus.STOPPED:
                continue
            oid = str(getattr(o, "order_id", "") or "")
            if not any(pref in oid for pref in candidate_prefixes):
                continue
            display = str(getattr(o, "display_name", "") or "")
            if not display or is_stop_marker(display):
                continue
            key = drug_key(getattr(o, "drug_id", "") or display)
            if key == stopped_key or not key:
                continue
            return display
        # stop_day is known but no START-D<day>- match found — return
        # None (stop-only YAML block, no replacement).
        return None

    # Fallback (stop_day is None only — e.g. hand-authored test fixtures
    # where the STOP marker's `ordered_datetime` cannot be diffed
    # against the encounter's `admission_datetime` to derive a day
    # index): first non-DISCONTINUE, non-stopped MED order that differs.
    # Same as the pre-#1416 heuristic. Production data always has
    # stop_day set post-fix, so this path fires only for tests.
    for o in orders:
        if getattr(o, "order_type", None) != OrderType.MEDICATION:
            continue
        if is_stop_order_id_lenient(o):
            continue
        if getattr(o, "status", None) == OrderStatus.STOPPED:
            continue
        display = str(getattr(o, "display_name", "") or "")
        if is_stop_marker(display):
            continue
        key = drug_key(getattr(o, "drug_id", "") or display)
        if key == stopped_key or not key:
            continue
        return display
    return None


def _marker_clinical_intent(orders, stopped_key: str) -> str:
    """Return the DISCONTINUE marker's `clinical_intent` for the given
    stopped drug key. `daily_loop` emits this as
    ``"Day N <archetype>: stop <drug>"`` (see `daily_loop.py:455`) —
    the `<archetype>` token (e.g. "treatment_resistant",
    "gradual_deterioration", "complicated_delayed") is a meaningful
    signal about WHY the stop fired, and is preferable to the
    pre-#1413 hardcoded "antibiotic stewardship" phrasing that
    contradicted the actual escalation semantics.
    """
    for o in orders:
        if getattr(o, "order_type", None) != OrderType.MEDICATION:
            continue
        if not is_stop_order_id_lenient(o):
            continue
        display = str(getattr(o, "display_name", "") or "")
        if not is_stop_marker(display):
            continue
        drug = stopped_drug(display)
        count("stop_marker.marker_clinical_intent.marker_seen")
        if drug_key(drug) != stopped_key:
            continue
        if getattr(o, "stop_reason", "") == STOP_REASON_RENAL_DOSE_CHANGE:
            continue  # a dose change (Issue #4316), not the stop's reason
        intent = str(getattr(o, "clinical_intent", "") or "")
        if intent:
            return intent
    return ""


def _log_treatment_change(
    patient,
    encounter_id: str,
    stopped_drug: str,
    stopped_drug_ja: str,
    replacement_agent: str | None,
    stop_day: int | None,
    clinical_intent: str,
    timestamp,
) -> None:
    """Issue #1403 + #1413: record a treatment-modification stop on
    ``patient.safety_skip_log`` so the narrative
    ``considered_but_not_prescribed`` Rule 2 "switch" cadence can say
    "X was discontinued on day N; Y started (clinical worsening per
    <archetype>)".

    Emits `event_type="switch"` (neutral) — the pre-#1413 default of
    `"deescalate"` mislabeled 100 % of production stops as
    de-escalations when they are actually escalations (see #1413).
    An explicit `stewardship_action: "de_escalate"` YAML flag or a
    spectrum-comparison verdict can upgrade to `"deescalate"` in a
    future change.
    """
    from clinosim.modules.drug_safety.verdict import (
        SafetySkipEntry,
        SafetyVerdict,
    )

    # Turn "Day 3 treatment_resistant: stop Cefazolin" into an
    # active_conflict phrase like "day 3 treatment-resistant course"
    # for the JA rationale variant.
    #
    # the pre-fix code inlined the raw
    # archetype slug (``treatment_resistant`` /
    # ``gradual_deterioration`` / ``complicated_delayed`` / …) into
    # both ``conflict_en`` and ``conflict_ja``. In JA that surfaced as
    # 「治療計画変更 (経過型: treatment_resistant)」 — a leak of ~1,100
    # raw archetype tokens across the JP p=10000 audit. Route the token
    # through ``_ARCHETYPE_JA/_ARCHETYPE_EN`` so JA reads 「治療計画変更
    # (経過型: 治療抵抗性)」.
    archetype = _extract_archetype(clinical_intent)
    if archetype:
        archetype_en = _localize_archetype(archetype, "en")
        archetype_ja = _localize_archetype(archetype, "ja")
        conflict_en = t("safety_text.treatment_plan_change_archetype", "en", archetype=archetype_en)
        conflict_ja = t("safety_text.treatment_plan_change_archetype", "ja", archetype=archetype_ja)
    else:
        archetype_en = ""
        archetype_ja = ""
        conflict_en = t("safety_text.treatment_plan_change", "en")
        conflict_ja = t("safety_text.treatment_plan_change", "ja")

    replacement_ja = replacement_agent
    if replacement_agent:
        try:
            from clinosim.locale.free_text import localize_drug_name_for_country

            replacement_ja = localize_drug_name_for_country(replacement_agent, "JP") or replacement_agent
        except Exception:  # noqa: BLE001 — never fail the enricher on i18n
            replacement_ja = replacement_agent
    verdict = SafetyVerdict(
        severity="moderate",
        rule_id="treatment-modification-switch",
        matched_classes=None,
        matched_active_drug=replacement_agent,
        rationale_en=(
            t("safety_text.treatment_switch_stop", "en", drug=stopped_drug)
            + (t("safety_text.treatment_switch_start", "en", drug=replacement_agent) if replacement_agent else "")
            + (f" ({archetype})" if archetype else "")
        ),
        # Issue #3107: the Japanese rationale names the drugs and the course
        # in Japanese.
        rationale_ja=(
            t("safety_text.treatment_switch_stop", "ja", drug=stopped_drug_ja or stopped_drug)
            + (t("safety_text.treatment_switch_start", "ja", drug=replacement_ja) if replacement_agent else "")
            + (f" ({archetype_ja})" if archetype else "")
        ),
        substitution_hint=replacement_agent,
    )
    ts = timestamp.isoformat() if hasattr(timestamp, "isoformat") else str(timestamp or "")
    # resolve the replacement-agent drug name to
    # katakana JA via the shared `load_narrative_display_dict` catalog so the narrative
    # renderer's ``substituted_with_ja`` clause emits 「メロペネム 1g 静注
    # 8時間毎」 rather than the raw English "Meropenem 1g IV q8h" that
    # leaked into 46 JP p=500 plan-section narratives pre-fix.
    # ``localize_drug_name_for_country`` is the same helper the FHIR emit path uses;
    # it handles substring drug + dose/route/frequency term translation.
    # Note: ``stopped_drug_ja`` is already resolved at the caller
    # (order.display_name_ja) so we do NOT re-localise it here.
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter_id,
            candidate_drug=stopped_drug,
            candidate_drug_ja=stopped_drug_ja,
            active_conflict=conflict_en,
            active_conflict_ja=conflict_ja,
            verdict=verdict,
            substituted_with=replacement_agent,
            substituted_with_ja=replacement_ja,
            context_hint=clinical_intent or "treatment_modifications switch",
            timestamp=ts,
            event_type="switch",
            stopped_on_day=stop_day,
        )
    )


def _extract_archetype(clinical_intent: str) -> str:
    """Parse the archetype token out of a DISCONTINUE marker's
    ``clinical_intent`` field. Format authored by ``daily_loop``:
    ``"Day 3 treatment_resistant: stop Cefazolin"``. Returns the
    archetype token ("treatment_resistant") or empty string.
    """
    if not clinical_intent:
        return ""
    # Format: "Day N <archetype>: stop <drug>"
    if ":" not in clinical_intent:
        return ""
    prefix = clinical_intent.split(":", 1)[0].strip()
    # prefix = "Day 3 treatment_resistant"
    parts = prefix.split(None, 2)
    if len(parts) < 3:
        return ""
    return parts[2].strip()


def align_switch_stop_days(record) -> None:
    """Date each ``switch`` event by the day its stopped drug last ran
    (Issue #3914).

    The event is first dated by the day of the ``DISCONTINUE`` marker, but a
    drug can stop being given before it (a class switch, ``supersede_orders``,
    drops the earlier antibiotic's doses when the new one starts, while the
    marker still ends the order later). Once the administrations are final
    the event takes the earlier of the marker's day and the hospital day of
    the drug's last given dose. An event whose drug has no given dose keeps
    the marker's day. RNG-free.
    """
    patient = getattr(record, "patient", None)
    log = getattr(patient, "safety_skip_log", None) or []
    encs = getattr(record, "encounters", None) or []
    encounter = getattr(record, "encounter", None) or (encs[0] if encs else None)
    adm_dt = getattr(encounter, "admission_datetime", None) if encounter else None
    if not log or adm_dt is None:
        return
    last_by_drug: dict[str, datetime] = {}
    for mar in getattr(record, "medication_administrations", None) or []:
        if getattr(mar, "status", "given") != "given":
            continue
        when = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None)
        key = drug_key(str(getattr(mar, "drug_id", "") or getattr(mar, "drug_name", "") or ""))
        if when is not None and key and (key not in last_by_drug or when > last_by_drug[key]):
            last_by_drug[key] = when
    for entry in log:
        if getattr(entry, "event_type", "") != "switch" or entry.stopped_on_day is None:
            continue
        if encounter is not None and entry.encounter_id != getattr(encounter, "encounter_id", entry.encounter_id):
            continue
        last = last_by_drug.get(drug_key(entry.candidate_drug))
        if last is None:
            continue
        last_day = max(0, int((last - adm_dt).total_seconds() // 86400) + 1)
        entry.stopped_on_day = min(entry.stopped_on_day, last_day)


__all__ = ["align_switch_stop_days", "enrich_discontinue_flip"]
