"""Synthea FHIR R4 (US Core / USCDI v3) Bronze -> Silver canonical adapter.

Parses unpacked Synthea FHIR R4 JSON transaction bundles into validated Pydantic v2
canonical models (``CanonicalPatient``, ``CanonicalCondition``, ``CanonicalObservation``,
``CanonicalEncounter``, and ``CanonicalPatientEpisode``), recording missing optional or
non-standard fields explicitly in ``data_quality_flags`` without crashing.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

import yaml

from vbc_windtunnel.adapters.base import BaseDataAdapter, compute_file_sha256
from vbc_windtunnel.schemas import (
    CanonicalCondition,
    CanonicalEncounter,
    CanonicalMedication,
    CanonicalObservation,
    CanonicalPatient,
    CanonicalPatientBundle,
    CanonicalPatientEpisode,
    ComplexityTier,
    ObservationValueType,
)

DEFAULT_MAPPING_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "mappings" / "synthea_fhir_r4.yaml"
)


def _canonical_record_sha256(resource: dict[str, Any]) -> str:
    payload = json.dumps(resource, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _strip_fhir_ref(reference: str | None) -> str | None:
    if not reference or not isinstance(reference, str):
        return None
    cleaned = reference.strip()
    if cleaned.startswith("urn:uuid:"):
        return cleaned[len("urn:uuid:") :]
    if "/" in cleaned and "?" not in cleaned:
        return cleaned.rsplit("/", 1)[-1]
    return cleaned or None


def _parse_iso_date(raw_value: str | None) -> date | None:
    if not raw_value or not isinstance(raw_value, str):
        return None
    text = raw_value.strip()
    if len(text) >= 10:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def _parse_iso_datetime(raw_value: str | None) -> datetime | None:
    if not raw_value or not isinstance(raw_value, str):
        return None
    text = raw_value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed_date = _parse_iso_date(text)
        if parsed_date is None:
            return None
        return datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _compute_age_years(birth_date: date, as_of_date: date) -> int:
    years = as_of_date.year - birth_date.year
    if (as_of_date.month, as_of_date.day) < (birth_date.month, birth_date.day):
        years -= 1
    return max(0, years)


def _first_coding(codeable_concept: Any) -> dict[str, Any]:
    if not isinstance(codeable_concept, dict):
        return {}
    codings = codeable_concept.get("coding")
    if isinstance(codings, list) and codings:
        first = codings[0]
        if isinstance(first, dict):
            return first
    return {}


class SyntheaFHIRAdapter(BaseDataAdapter):
    """Pluggable Bronze -> Silver adapter for Synthea FHIR R4 JSON transaction bundles."""

    def __init__(self, mapping_path: Path | None = None) -> None:
        super().__init__()
        resolved_mapping = Path(mapping_path) if mapping_path is not None else DEFAULT_MAPPING_PATH
        if not resolved_mapping.exists():
            raise FileNotFoundError(f"Synthea FHIR R4 mapping file not found: {resolved_mapping}")
        with resolved_mapping.open("r", encoding="utf-8") as handle:
            self._mapping: dict[str, Any] = yaml.safe_load(handle) or {}

        self._source_system: str = str(self._mapping.get("source_system", "synthea_fhir_r4"))
        self._reference_date_str: str = str(self._mapping.get("reference_date", "2026-12-01"))
        ref_date = _parse_iso_date(self._reference_date_str)
        if ref_date is None:
            raise ValueError(f"Invalid reference_date in mapping YAML: {self._reference_date_str}")
        self._reference_date: date = ref_date
        self._reference_dt: datetime = datetime(
            ref_date.year, ref_date.month, ref_date.day, 23, 59, 59, tzinfo=timezone.utc
        )

    @property
    def source_system(self) -> str:
        return self._source_system

    def discover_bundle_files(self, source_path: Path) -> list[Path]:
        """Discover JSON bundle files directly in ``source_path`` or inside a ``fhir/`` subfolder."""
        source_path = Path(source_path)
        if not source_path.exists():
            raise FileNotFoundError(f"Raw Synthea directory does not exist: {source_path}")
        if source_path.is_file():
            return [source_path]

        fhir_subdir = source_path / "fhir"
        direct_jsons = sorted(p for p in source_path.glob("*.json") if p.is_file())
        if direct_jsons:
            return direct_jsons
        if fhir_subdir.is_dir():
            subdir_jsons = sorted(p for p in fhir_subdir.glob("*.json") if p.is_file())
            if subdir_jsons:
                return subdir_jsons
        return sorted(p for p in source_path.rglob("*.json") if p.is_file())

    def iter_canonical_bundles(self, source_path: Path) -> Iterator[CanonicalPatientBundle]:
        """Stream and validate patient bundles from ``source_path``."""
        source_root = Path(source_path)
        json_files = self.discover_bundle_files(source_root)
        self._last_raw_files_scanned = len(json_files)
        self._last_skipped_files = []

        non_patient_prefixes = tuple(self._mapping.get("non_patient_bundle_prefixes", []))

        for bundle_path in json_files:
            rel_name = (
                str(bundle_path.relative_to(source_root))
                if source_root.is_dir()
                else bundle_path.name
            )
            if non_patient_prefixes and bundle_path.name.startswith(non_patient_prefixes):
                self._last_skipped_files.append(rel_name)
                continue

            parsed_bundle = self.parse_bundle_file(bundle_path, source_file_label=rel_name)
            if parsed_bundle is None:
                self._last_skipped_files.append(rel_name)
                continue
            yield parsed_bundle

    def parse_bundle_file(
        self,
        bundle_path: Path,
        source_file_label: str | None = None,
    ) -> CanonicalPatientBundle | None:
        """Parse a single Synthea FHIR R4 JSON file into a ``CanonicalPatientBundle``."""
        bundle_path = Path(bundle_path)
        file_label = source_file_label or bundle_path.name
        bundle_sha256 = compute_file_sha256(bundle_path)

        with bundle_path.open("r", encoding="utf-8") as handle:
            raw_doc = json.load(handle)

        if not isinstance(raw_doc, dict) or raw_doc.get("resourceType") != "Bundle":
            return None

        entries = raw_doc.get("entry")
        if not isinstance(entries, list):
            return None

        patient_resources: list[dict[str, Any]] = []
        condition_resources: list[dict[str, Any]] = []
        observation_resources: list[dict[str, Any]] = []
        encounter_resources: list[dict[str, Any]] = []
        medication_resources: list[dict[str, Any]] = []

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            resource = entry.get("resource")
            if not isinstance(resource, dict):
                continue
            rtype = resource.get("resourceType")
            if rtype == "Patient":
                patient_resources.append(resource)
            elif rtype == "Condition":
                condition_resources.append(resource)
            elif rtype == "Observation":
                observation_resources.append(resource)
            elif rtype == "Encounter":
                encounter_resources.append(resource)
            elif rtype in {"MedicationRequest", "MedicationStatement"}:
                medication_resources.append(resource)

        if not patient_resources:
            return None

        patient = self._parse_patient(
            patient_resources[0],
            source_file=file_label,
            extra_patient_count=len(patient_resources) - 1,
        )
        conditions = [
            self._parse_condition(
                res,
                fallback_patient_id=patient.patient_id,
                source_file=file_label,
                idx=idx,
            )
            for idx, res in enumerate(condition_resources)
        ]
        observations = [
            self._parse_observation(
                res,
                fallback_patient_id=patient.patient_id,
                source_file=file_label,
                idx=idx,
            )
            for idx, res in enumerate(observation_resources)
        ]
        encounters = [
            self._parse_encounter(
                res,
                fallback_patient_id=patient.patient_id,
                source_file=file_label,
                idx=idx,
            )
            for idx, res in enumerate(encounter_resources)
        ]
        medications = [
            self._parse_medication(
                res,
                fallback_patient_id=patient.patient_id,
                source_file=file_label,
                idx=idx,
            )
            for idx, res in enumerate(medication_resources)
        ]
        episode = self._build_patient_episode(
            patient=patient,
            conditions=conditions,
            observations=observations,
            encounters=encounters,
            source_file=file_label,
            source_bundle_hash=bundle_sha256,
        )

        return CanonicalPatientBundle(
            patient=patient,
            conditions=conditions,
            observations=observations,
            encounters=encounters,
            medications=medications,
            episode=episode,
        )

    def _parse_patient(
        self,
        resource: dict[str, Any],
        source_file: str,
        extra_patient_count: int = 0,
    ) -> CanonicalPatient:
        flags: list[str] = []
        uris = self._mapping.get("fhir_uris", {})
        record_hash = _canonical_record_sha256(resource)

        if extra_patient_count > 0:
            flags.append("MULTIPLE_PATIENTS_IN_BUNDLE")

        patient_id = str(resource.get("id") or "").strip()
        if not patient_id:
            patient_id = f"synthetic_pat_{record_hash[:16]}"
            flags.append("MISSING_PATIENT_ID")

        # MRN extraction
        mrn: str | None = None
        mrn_code = uris.get("mrn_type_code", "MR")
        for ident in resource.get("identifier") or []:
            if not isinstance(ident, dict):
                continue
            type_coding = _first_coding(ident.get("type"))
            if type_coding.get("code") == mrn_code and ident.get("value"):
                mrn = str(ident["value"])
                break
        if mrn is None:
            flags.append("MISSING_MRN")

        # Name extraction
        family_name: str | None = None
        given_name: str | None = None
        names = resource.get("name")
        if isinstance(names, list) and names:
            selected_name = next(
                (n for n in names if isinstance(n, dict) and n.get("use") == "official"),
                names[0] if isinstance(names[0], dict) else {},
            )
            family_name = selected_name.get("family")
            given_list = selected_name.get("given")
            if isinstance(given_list, list) and given_list:
                given_name = " ".join(str(g) for g in given_list if g)
        if not family_name:
            flags.append("MISSING_FAMILY_NAME")
        if not given_name:
            flags.append("MISSING_GIVEN_NAME")

        # Deceased status (checked prior to age calculation)
        deceased_dt_raw = resource.get("deceasedDateTime")
        deceased_bool_raw = resource.get("deceasedBoolean")
        is_deceased = False
        deceased_datetime: str | None = None
        age_as_of_date = self._reference_date

        if deceased_dt_raw:
            is_deceased = True
            deceased_datetime = str(deceased_dt_raw)
            parsed_death_date = _parse_iso_date(deceased_datetime)
            if parsed_death_date is not None:
                age_as_of_date = min(self._reference_date, parsed_death_date)
            else:
                flags.append("INVALID_DECEASED_DATETIME")
        elif isinstance(deceased_bool_raw, bool) and deceased_bool_raw:
            is_deceased = True
            flags.append("DECEASED_WITHOUT_TIMESTAMP")

        # Birth date & deterministic age
        raw_birth_date = resource.get("birthDate")
        birth_date_str: str | None = None
        age_years: int | None = None
        if not raw_birth_date:
            flags.append("MISSING_BIRTH_DATE")
        else:
            parsed_birth = _parse_iso_date(str(raw_birth_date))
            if parsed_birth is None:
                flags.append("INVALID_BIRTH_DATE")
            else:
                birth_date_str = parsed_birth.isoformat()
                age_years = _compute_age_years(parsed_birth, age_as_of_date)

        # Gender
        gender = resource.get("gender")
        administrative_gender = str(gender).strip().lower() if gender else None
        if not administrative_gender:
            flags.append("MISSING_GENDER")
        elif administrative_gender not in {"male", "female", "other", "unknown"}:
            flags.append("NON_STANDARD_GENDER")

        # US Core & Synthea extensions
        birth_sex: str | None = None
        race_code: str | None = None
        race_display: str | None = None
        ethnicity_code: str | None = None
        ethnicity_display: str | None = None
        qaly: float | None = None
        daly: float | None = None

        race_url = uris.get("us_core_race")
        ethnicity_url = uris.get("us_core_ethnicity")
        birthsex_url = uris.get("us_core_birthsex")
        qaly_url = uris.get("synthea_qaly")
        daly_url = uris.get("synthea_daly")

        for ext in resource.get("extension") or []:
            if not isinstance(ext, dict):
                continue
            url = ext.get("url")
            if url == birthsex_url and ext.get("valueCode"):
                birth_sex = str(ext["valueCode"])
            elif url == race_url:
                race_code, race_display = self._extract_omb_extension(ext)
            elif url == ethnicity_url:
                ethnicity_code, ethnicity_display = self._extract_omb_extension(ext)
            elif url == qaly_url and ext.get("valueDecimal") is not None:
                try:
                    qaly = float(ext["valueDecimal"])
                except (TypeError, ValueError):
                    flags.append("INVALID_QALY_DECIMAL")
            elif url == daly_url and ext.get("valueDecimal") is not None:
                try:
                    daly = float(ext["valueDecimal"])
                except (TypeError, ValueError):
                    flags.append("INVALID_DALY_DECIMAL")

        if birth_sex is None:
            flags.append("MISSING_US_CORE_BIRTHSEX")
        if race_code is None and race_display is None:
            flags.append("MISSING_US_CORE_RACE")
        if ethnicity_code is None and ethnicity_display is None:
            flags.append("MISSING_US_CORE_ETHNICITY")

        # Marital status
        marital_coding = _first_coding(resource.get("maritalStatus"))
        marital_status_code = marital_coding.get("code")
        if not marital_status_code:
            marital_text = (
                resource.get("maritalStatus", {}).get("text")
                if isinstance(resource.get("maritalStatus"), dict)
                else None
            )
            marital_status_code = str(marital_text) if marital_text else None
        if not marital_status_code:
            flags.append("MISSING_MARITAL_STATUS")

        # Preferred language
        preferred_language: str | None = None
        comms = resource.get("communication")
        if isinstance(comms, list) and comms and isinstance(comms[0], dict):
            lang_obj = comms[0].get("language")
            lang_coding = _first_coding(lang_obj)
            preferred_language = lang_coding.get("code") or (
                lang_obj.get("text") if isinstance(lang_obj, dict) else None
            )
        if not preferred_language:
            flags.append("MISSING_PREFERRED_LANGUAGE")

        # Address
        city: str | None = None
        state: str | None = None
        postal_code: str | None = None
        addresses = resource.get("address")
        if isinstance(addresses, list) and addresses and isinstance(addresses[0], dict):
            addr = addresses[0]
            city = addr.get("city")
            state = addr.get("state")
            postal_code = addr.get("postalCode")
            if not postal_code:
                flags.append("MISSING_POSTAL_CODE")
        else:
            flags.append("MISSING_ADDRESS")

        return CanonicalPatient(
            patient_id=patient_id,
            mrn=mrn,
            family_name=family_name,
            given_name=given_name,
            birth_date=birth_date_str,
            age_years=age_years,
            administrative_gender=administrative_gender,
            birth_sex=birth_sex,
            race_code=race_code,
            race_display=race_display,
            ethnicity_code=ethnicity_code,
            ethnicity_display=ethnicity_display,
            marital_status_code=marital_status_code,
            preferred_language=preferred_language,
            city=city,
            state=state,
            postal_code=postal_code,
            is_deceased=is_deceased,
            deceased_datetime=deceased_datetime,
            qaly=qaly,
            daly=daly,
            source_system=self.source_system,
            source_file=source_file,
            source_record_hash=record_hash,
            data_quality_flags=flags,
        )

    @staticmethod
    def _extract_omb_extension(ext: dict[str, Any]) -> tuple[str | None, str | None]:
        code: str | None = None
        display: str | None = None
        text_fallback: str | None = None
        for sub_ext in ext.get("extension") or []:
            if not isinstance(sub_ext, dict):
                continue
            sub_url = sub_ext.get("url")
            if sub_url == "ombCategory" and isinstance(sub_ext.get("valueCoding"), dict):
                vc = sub_ext["valueCoding"]
                code = str(vc["code"]) if vc.get("code") else code
                display = str(vc["display"]) if vc.get("display") else display
            elif sub_url == "text" and sub_ext.get("valueString"):
                text_fallback = str(sub_ext["valueString"])
        return code, display or text_fallback

    def _parse_condition(
        self,
        resource: dict[str, Any],
        fallback_patient_id: str,
        source_file: str,
        idx: int,
    ) -> CanonicalCondition:
        flags: list[str] = []
        record_hash = _canonical_record_sha256(resource)

        condition_id = str(resource.get("id") or "").strip()
        if not condition_id:
            condition_id = f"synthetic_cond_{fallback_patient_id}_{idx}_{record_hash[:8]}"
            flags.append("MISSING_CONDITION_ID")

        subject_ref = (
            _strip_fhir_ref(resource.get("subject", {}).get("reference"))
            if isinstance(resource.get("subject"), dict)
            else None
        )
        if not subject_ref:
            subject_ref = fallback_patient_id
            flags.append("MISSING_SUBJECT_REF")

        encounter_id = (
            _strip_fhir_ref(resource.get("encounter", {}).get("reference"))
            if isinstance(resource.get("encounter"), dict)
            else None
        )
        if not encounter_id:
            flags.append("MISSING_ENCOUNTER_REF")

        clinical_status = _first_coding(resource.get("clinicalStatus")).get("code")
        if not clinical_status:
            flags.append("MISSING_CLINICAL_STATUS")

        verification_status = _first_coding(resource.get("verificationStatus")).get("code")
        if not verification_status:
            flags.append("MISSING_VERIFICATION_STATUS")

        category_code: str | None = None
        categories = resource.get("category")
        if isinstance(categories, list) and categories:
            category_code = _first_coding(categories[0]).get("code")
        if not category_code:
            flags.append("MISSING_CATEGORY_CODE")

        code_obj = resource.get("code") if isinstance(resource.get("code"), dict) else {}
        primary_coding = _first_coding(code_obj)
        code_system = primary_coding.get("system")
        if not code_system:
            flags.append("MISSING_CODE_SYSTEM")

        code = str(primary_coding.get("code") or "").strip()
        if not code:
            code = "UNKNOWN"
            flags.append("MISSING_CONDITION_CODE")

        display = primary_coding.get("display") or code_obj.get("text")
        if not display:
            flags.append("MISSING_CONDITION_DISPLAY")

        onset_datetime = (
            str(resource["onsetDateTime"]) if resource.get("onsetDateTime") else None
        )
        if not onset_datetime:
            flags.append("MISSING_ONSET_DATETIME")

        abatement_datetime = (
            str(resource["abatementDateTime"]) if resource.get("abatementDateTime") else None
        )
        recorded_date = (
            str(resource["recordedDate"]) if resource.get("recordedDate") else None
        )
        if not recorded_date:
            flags.append("MISSING_RECORDED_DATE")

        if clinical_status:
            is_active = clinical_status in {"active", "recurrence", "relapse"}
        else:
            is_active = abatement_datetime is None

        chronic_domain = self._classify_chronic_domain(code=code, display=display)
        is_chronic_clinical = bool(is_active and chronic_domain is not None)

        return CanonicalCondition(
            condition_id=condition_id,
            patient_id=subject_ref,
            encounter_id=encounter_id,
            clinical_status=clinical_status,
            verification_status=verification_status,
            category_code=category_code,
            code_system=code_system,
            code=code,
            display=display,
            is_active=is_active,
            is_chronic_clinical=is_chronic_clinical,
            chronic_domain=chronic_domain,
            onset_datetime=onset_datetime,
            abatement_datetime=abatement_datetime,
            recorded_date=recorded_date,
            source_system=self.source_system,
            source_file=source_file,
            source_record_hash=record_hash,
            data_quality_flags=flags,
        )

    def _classify_chronic_domain(self, code: str, display: str | None) -> str | None:
        exclusions = self._mapping.get("non_clinical_condition_exclusions", {})
        excluded_codes = set(str(c) for c in exclusions.get("codes", []))
        if code in excluded_codes:
            return None

        display_lower = (display or "").lower()
        for substr in exclusions.get("display_substrings", []):
            if str(substr).lower() in display_lower:
                return None

        domains_cfg = self._mapping.get("chronic_condition_domains", {})
        for domain_name, rules in domains_cfg.items():
            if not isinstance(rules, dict):
                continue
            domain_codes = {str(c) for c in rules.get("codes", [])}
            if code in domain_codes:
                return str(domain_name)

        for domain_name, rules in domains_cfg.items():
            if not isinstance(rules, dict):
                continue
            for kw in rules.get("keywords", []):
                if str(kw).lower() in display_lower:
                    return str(domain_name)

        return None

    def _parse_observation(
        self,
        resource: dict[str, Any],
        fallback_patient_id: str,
        source_file: str,
        idx: int,
    ) -> CanonicalObservation:
        flags: list[str] = []
        record_hash = _canonical_record_sha256(resource)
        loinc_cfg = self._mapping.get("observation_loinc", {})

        observation_id = str(resource.get("id") or "").strip()
        if not observation_id:
            observation_id = f"synthetic_obs_{fallback_patient_id}_{idx}_{record_hash[:8]}"
            flags.append("MISSING_OBSERVATION_ID")

        subject_ref = (
            _strip_fhir_ref(resource.get("subject", {}).get("reference"))
            if isinstance(resource.get("subject"), dict)
            else None
        )
        if not subject_ref:
            subject_ref = fallback_patient_id
            flags.append("MISSING_SUBJECT_REF")

        encounter_id = (
            _strip_fhir_ref(resource.get("encounter", {}).get("reference"))
            if isinstance(resource.get("encounter"), dict)
            else None
        )
        if not encounter_id:
            flags.append("MISSING_ENCOUNTER_REF")

        status = str(resource["status"]) if resource.get("status") else None
        if not status:
            flags.append("MISSING_OBSERVATION_STATUS")

        category_code: str | None = None
        categories = resource.get("category")
        if isinstance(categories, list) and categories:
            category_code = _first_coding(categories[0]).get("code")
        if not category_code:
            flags.append("MISSING_CATEGORY_CODE")

        code_obj = resource.get("code") if isinstance(resource.get("code"), dict) else {}
        primary_coding = _first_coding(code_obj)
        code_system = primary_coding.get("system")
        if not code_system:
            flags.append("MISSING_CODE_SYSTEM")

        code = str(primary_coding.get("code") or "").strip()
        if not code:
            code = "UNKNOWN"
            flags.append("MISSING_OBSERVATION_CODE")

        display = primary_coding.get("display") or code_obj.get("text")
        if not display:
            flags.append("MISSING_OBSERVATION_DISPLAY")

        effective_datetime: str | None = None
        if resource.get("effectiveDateTime"):
            effective_datetime = str(resource["effectiveDateTime"])
        elif isinstance(resource.get("effectivePeriod"), dict) and resource["effectivePeriod"].get(
            "start"
        ):
            effective_datetime = str(resource["effectivePeriod"]["start"])
        else:
            flags.append("MISSING_EFFECTIVE_DATETIME")

        issued_datetime = str(resource["issued"]) if resource.get("issued") else None

        value_type: ObservationValueType = "missing"
        value_numeric: float | None = None
        value_unit: str | None = None
        value_code: str | None = None
        value_string: str | None = None
        systolic_bp_mmhg: float | None = None
        diastolic_bp_mmhg: float | None = None
        component_count = 0

        if isinstance(resource.get("valueQuantity"), dict):
            vq = resource["valueQuantity"]
            value_type = "quantity"
            raw_val = vq.get("value")
            if raw_val is not None:
                try:
                    value_numeric = float(raw_val)
                except (TypeError, ValueError):
                    flags.append("NON_NUMERIC_QUANTITY_VALUE")
            else:
                flags.append("MISSING_QUANTITY_NUMERIC_VALUE")
            value_unit = vq.get("unit") or vq.get("code")
            if not value_unit:
                flags.append("MISSING_VALUE_UNIT")
        elif isinstance(resource.get("valueCodeableConcept"), dict):
            vcc = resource["valueCodeableConcept"]
            value_type = "codeable_concept"
            vcoding = _first_coding(vcc)
            value_code = vcoding.get("code")
            value_string = vcoding.get("display") or vcc.get("text")
            if not value_code and not value_string:
                flags.append("EMPTY_CODEABLE_CONCEPT_VALUE")
        elif resource.get("valueString") is not None:
            value_type = "string"
            value_string = str(resource["valueString"])
        elif isinstance(resource.get("valueBoolean"), bool):
            value_type = "boolean"
            value_string = "true" if resource["valueBoolean"] else "false"
        elif isinstance(resource.get("valueInteger"), int):
            value_type = "integer"
            value_numeric = float(resource["valueInteger"])
        elif isinstance(resource.get("component"), list) and resource["component"]:
            components = [c for c in resource["component"] if isinstance(c, dict)]
            component_count = len(components)
            value_type = "components"
            systolic_codes = set(loinc_cfg.get("systolic_bp", ["8480-6"]))
            diastolic_codes = set(loinc_cfg.get("diastolic_bp", ["8462-4"]))
            bp_panel_codes = set(loinc_cfg.get("blood_pressure_panel", ["85354-9"]))

            summary_parts: list[str] = []
            for comp in components:
                comp_coding = _first_coding(comp.get("code"))
                comp_code = str(comp_coding.get("code") or "")
                comp_label = comp_coding.get("display") or comp_code
                if isinstance(comp.get("valueQuantity"), dict):
                    cvq = comp["valueQuantity"]
                    cval = cvq.get("value")
                    cunit = cvq.get("unit") or cvq.get("code") or ""
                    if cval is not None:
                        try:
                            cnum = float(cval)
                            if comp_code in systolic_codes:
                                systolic_bp_mmhg = cnum
                            elif comp_code in diastolic_codes:
                                diastolic_bp_mmhg = cnum
                            summary_parts.append(f"{comp_label}={cnum} {cunit}".strip())
                        except (TypeError, ValueError):
                            flags.append("NON_NUMERIC_COMPONENT_QUANTITY")
                elif isinstance(comp.get("valueCodeableConcept"), dict):
                    cvcc = comp["valueCodeableConcept"]
                    ctext = _first_coding(cvcc).get("display") or cvcc.get("text")
                    if ctext:
                        summary_parts.append(f"{comp_label}={ctext}")
                elif comp.get("valueString") is not None:
                    summary_parts.append(f"{comp_label}={comp['valueString']}")

            if code in bp_panel_codes:
                if systolic_bp_mmhg is None:
                    flags.append("BP_PANEL_MISSING_SYSTOLIC")
                if diastolic_bp_mmhg is None:
                    flags.append("BP_PANEL_MISSING_DIASTOLIC")
                if systolic_bp_mmhg is not None and diastolic_bp_mmhg is not None:
                    value_string = f"{systolic_bp_mmhg:.1f}/{diastolic_bp_mmhg:.1f} mm[Hg]"
                    value_unit = "mm[Hg]"
                else:
                    value_string = "; ".join(summary_parts[:5]) or None
            else:
                value_string = "; ".join(summary_parts[:5]) or f"{component_count} components"
        else:
            value_type = "missing"
            if resource.get("dataAbsentReason"):
                flags.append("DATA_ABSENT_REASON_PRESENT")
            else:
                flags.append("MISSING_OBSERVATION_VALUE")

        return CanonicalObservation(
            observation_id=observation_id,
            patient_id=subject_ref,
            encounter_id=encounter_id,
            status=status,
            category_code=category_code,
            code_system=code_system,
            code=code,
            display=display,
            effective_datetime=effective_datetime,
            issued_datetime=issued_datetime,
            value_type=value_type,
            value_numeric=value_numeric,
            value_unit=value_unit,
            value_code=value_code,
            value_string=value_string,
            systolic_bp_mmhg=systolic_bp_mmhg,
            diastolic_bp_mmhg=diastolic_bp_mmhg,
            component_count=component_count,
            source_system=self.source_system,
            source_file=source_file,
            source_record_hash=record_hash,
            data_quality_flags=flags,
        )

    def _parse_encounter(
        self,
        resource: dict[str, Any],
        fallback_patient_id: str,
        source_file: str,
        idx: int,
    ) -> CanonicalEncounter:
        flags: list[str] = []
        record_hash = _canonical_record_sha256(resource)
        uris = self._mapping.get("fhir_uris", {})
        ambulatory_codes = set(uris.get("ambulatory_class_codes", ["AMB", "WELLNESS"]))

        encounter_id = str(resource.get("id") or "").strip()
        if not encounter_id:
            encounter_id = f"synthetic_enc_{fallback_patient_id}_{idx}_{record_hash[:8]}"
            flags.append("MISSING_ENCOUNTER_ID")

        subject_ref = (
            _strip_fhir_ref(resource.get("subject", {}).get("reference"))
            if isinstance(resource.get("subject"), dict)
            else None
        )
        if not subject_ref:
            subject_ref = fallback_patient_id
            flags.append("MISSING_SUBJECT_REF")

        status = str(resource["status"]) if resource.get("status") else None
        if not status:
            flags.append("MISSING_ENCOUNTER_STATUS")

        class_obj = resource.get("class")
        class_code: str | None = None
        if isinstance(class_obj, dict) and class_obj.get("code"):
            class_code = str(class_obj["code"]).upper()
        if not class_code:
            flags.append("MISSING_ENCOUNTER_CLASS")

        type_system: str | None = None
        type_code: str | None = None
        type_display: str | None = None
        types = resource.get("type")
        if isinstance(types, list) and types and isinstance(types[0], dict):
            tcoding = _first_coding(types[0])
            type_system = tcoding.get("system")
            type_code = tcoding.get("code")
            type_display = tcoding.get("display") or types[0].get("text")
        if not type_code:
            flags.append("MISSING_ENCOUNTER_TYPE")

        reason_code: str | None = None
        reason_display: str | None = None
        reasons = resource.get("reasonCode")
        if isinstance(reasons, list) and reasons and isinstance(reasons[0], dict):
            rcoding = _first_coding(reasons[0])
            reason_code = rcoding.get("code")
            reason_display = rcoding.get("display") or reasons[0].get("text")
        else:
            flags.append("MISSING_REASON_CODE")

        period = resource.get("period") if isinstance(resource.get("period"), dict) else {}
        start_datetime = str(period["start"]) if period.get("start") else None
        end_datetime = str(period["end"]) if period.get("end") else None
        duration_minutes: float | None = None

        if not start_datetime:
            flags.append("MISSING_START_DATETIME")
        if not end_datetime:
            flags.append("MISSING_END_DATETIME")

        if start_datetime and end_datetime:
            dt_start = _parse_iso_datetime(start_datetime)
            dt_end = _parse_iso_datetime(end_datetime)
            if dt_start is None or dt_end is None:
                flags.append("INVALID_ENCOUNTER_PERIOD")
            else:
                delta_min = (dt_end - dt_start).total_seconds() / 60.0
                if delta_min < 0:
                    flags.append("NEGATIVE_ENCOUNTER_DURATION")
                    duration_minutes = 0.0
                else:
                    duration_minutes = round(delta_min, 2)

        performer_npi: str | None = None
        performer_display: str | None = None
        participants = resource.get("participant")
        if isinstance(participants, list) and participants and isinstance(participants[0], dict):
            indiv = participants[0].get("individual")
            if isinstance(indiv, dict):
                performer_display = indiv.get("display")
                ref = str(indiv.get("reference") or "")
                if "|" in ref:
                    performer_npi = ref.rsplit("|", 1)[-1]
                elif ref:
                    performer_npi = _strip_fhir_ref(ref)
        if not performer_display and not performer_npi:
            flags.append("MISSING_PERFORMER")
        elif not performer_npi:
            flags.append("MISSING_PERFORMER_NPI")

        organization_display: str | None = None
        if isinstance(resource.get("serviceProvider"), dict):
            organization_display = resource["serviceProvider"].get("display")
        if not organization_display:
            flags.append("MISSING_ORGANIZATION")

        location_display: str | None = None
        locations = resource.get("location")
        if isinstance(locations, list) and locations and isinstance(locations[0], dict):
            loc_inner = locations[0].get("location")
            if isinstance(loc_inner, dict):
                location_display = loc_inner.get("display")
        if not location_display:
            flags.append("MISSING_LOCATION")

        is_ambulatory = bool(class_code in ambulatory_codes)

        return CanonicalEncounter(
            encounter_id=encounter_id,
            patient_id=subject_ref,
            status=status,
            class_code=class_code,
            type_system=type_system,
            type_code=type_code,
            type_display=type_display,
            reason_code=reason_code,
            reason_display=reason_display,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            duration_minutes=duration_minutes,
            performer_npi=performer_npi,
            performer_display=performer_display,
            organization_display=organization_display,
            location_display=location_display,
            is_ambulatory=is_ambulatory,
            source_system=self.source_system,
            source_file=source_file,
            source_record_hash=record_hash,
            data_quality_flags=flags,
        )

    def _parse_medication(
        self,
        resource: dict[str, Any],
        fallback_patient_id: str,
        source_file: str,
        idx: int,
    ) -> CanonicalMedication:
        flags: list[str] = []
        record_hash = _canonical_record_sha256(resource)
        raw_rtype = str(resource.get("resourceType") or "MedicationRequest")
        resource_type = (
            "MedicationStatement" if raw_rtype == "MedicationStatement" else "MedicationRequest"
        )

        medication_id = str(resource.get("id") or "").strip()
        if not medication_id:
            medication_id = f"synthetic_med_{fallback_patient_id}_{idx}_{record_hash[:8]}"
            flags.append("MISSING_MEDICATION_ID")

        subject_ref = (
            _strip_fhir_ref(resource.get("subject", {}).get("reference"))
            if isinstance(resource.get("subject"), dict)
            else None
        )
        if not subject_ref:
            subject_ref = fallback_patient_id
            flags.append("MISSING_SUBJECT_REF")

        enc_obj = resource.get("encounter") or resource.get("context")
        encounter_id = (
            _strip_fhir_ref(enc_obj.get("reference")) if isinstance(enc_obj, dict) else None
        )

        status_raw = resource.get("status")
        status = str(status_raw).strip() if status_raw else None
        if not status:
            flags.append("MISSING_MEDICATION_STATUS")
        intent_raw = resource.get("intent")
        intent = str(intent_raw).strip() if intent_raw else None

        med_cc = resource.get("medicationCodeableConcept")
        rxnorm_code: str | None = None
        code_system: str | None = None
        medication_name: str | None = None
        if isinstance(med_cc, dict):
            codings = [c for c in (med_cc.get("coding") or []) if isinstance(c, dict)]
            preferred = next(
                (
                    c
                    for c in codings
                    if "rxnorm" in str(c.get("system") or "").lower()
                ),
                codings[0] if codings else {},
            )
            if preferred.get("code"):
                rxnorm_code = str(preferred["code"]).strip()
            if preferred.get("system"):
                code_system = str(preferred["system"]).strip()
            if preferred.get("display"):
                medication_name = str(preferred["display"]).strip()
            elif med_cc.get("text"):
                medication_name = str(med_cc["text"]).strip()
        elif isinstance(resource.get("medicationReference"), dict):
            disp = resource["medicationReference"].get("display")
            if disp:
                medication_name = str(disp).strip()

        if not medication_name:
            medication_name = rxnorm_code or "UNKNOWN_MEDICATION"
            flags.append("MISSING_MEDICATION_NAME")

        # Extract concise dosage text from dosageInstruction (MedicationRequest) or dosage (MedicationStatement)
        dosage_list = resource.get("dosageInstruction") or resource.get("dosage") or []
        dosage_text: str | None = None
        if isinstance(dosage_list, list) and dosage_list and isinstance(dosage_list[0], dict):
            d0 = dosage_list[0]
            if d0.get("text"):
                dosage_text = str(d0["text"]).strip()
            else:
                parts: list[str] = []
                dose_and_rate = d0.get("doseAndRate")
                if isinstance(dose_and_rate, list) and dose_and_rate and isinstance(dose_and_rate[0], dict):
                    dq = dose_and_rate[0].get("doseQuantity")
                    if isinstance(dq, dict) and dq.get("value") is not None:
                        unit = str(dq.get("unit") or "").strip()
                        parts.append(f"{dq['value']} {unit}".strip())
                timing = d0.get("timing")
                if isinstance(timing, dict) and isinstance(timing.get("repeat"), dict):
                    rep = timing["repeat"]
                    freq = rep.get("frequency")
                    period = rep.get("period")
                    p_unit = rep.get("periodUnit")
                    if freq is not None and period is not None and p_unit:
                        parts.append(f"{freq}x per {period} {p_unit}")
                if d0.get("asNeededBoolean") is True:
                    parts.append("as needed")
                if parts:
                    dosage_text = "; ".join(parts)

        authored_raw = (
            resource.get("authoredOn")
            or resource.get("effectiveDateTime")
            or resource.get("dateAsserted")
        )
        authored_datetime = str(authored_raw).strip() if authored_raw else None
        is_active = bool(status and status.lower() == "active")

        return CanonicalMedication(
            medication_id=medication_id,
            patient_id=subject_ref,
            encounter_id=encounter_id,
            resource_type=resource_type,  # type: ignore[arg-type]
            status=status,
            intent=intent,
            rxnorm_code=rxnorm_code,
            code_system=code_system,
            medication_name=medication_name,
            dosage_text=dosage_text,
            authored_datetime=authored_datetime,
            is_active=is_active,
            source_system=self.source_system,
            source_file=source_file,
            source_record_hash=record_hash,
            data_quality_flags=flags,
        )

    def _build_patient_episode(
        self,
        patient: CanonicalPatient,
        conditions: list[CanonicalCondition],
        observations: list[CanonicalObservation],
        encounters: list[CanonicalEncounter],
        source_file: str,
        source_bundle_hash: str,
    ) -> CanonicalPatientEpisode:
        flags: list[str] = []
        uris = self._mapping.get("fhir_uris", {})
        loinc_cfg = self._mapping.get("observation_loinc", {})
        acute_codes = set(uris.get("acute_utilization_class_codes", ["EMER", "IMP", "ACUTE"]))

        # Propagate critical patient-level demographic flags
        for critical_flag in ("MISSING_BIRTH_DATE", "INVALID_BIRTH_DATE", "MISSING_GENDER"):
            if critical_flag in patient.data_quality_flags:
                flags.append(critical_flag)

        if patient.is_deceased:
            flags.append("DECEASED_PATIENT")
        if patient.age_years is not None and patient.age_years < 18:
            flags.append("PEDIATRIC_PATIENT")

        # Encounter aggregation
        total_encounters = len(encounters)
        ambulatory_encounters = [e for e in encounters if e.is_ambulatory]
        ed_or_inpatient_count = sum(1 for e in encounters if (e.class_code or "") in acute_codes)

        if total_encounters == 0:
            flags.append("NO_ENCOUNTERS_RECORDED")
        if not ambulatory_encounters:
            flags.append("NO_AMBULATORY_ENCOUNTERS")

        candidate_encounters = ambulatory_encounters if ambulatory_encounters else encounters
        index_encounter_id: str | None = None
        index_encounter_datetime: str | None = None
        if candidate_encounters:
            sorted_enc = sorted(
                candidate_encounters,
                key=lambda e: (e.start_datetime or "", e.encounter_id),
            )
            latest_enc = sorted_enc[-1]
            index_encounter_id = latest_enc.encounter_id
            index_encounter_datetime = latest_enc.start_datetime

        # Active & chronic clinical conditions
        active_conditions = [c for c in conditions if c.is_active]
        active_condition_codes = sorted({c.code for c in active_conditions if c.code != "UNKNOWN"})
        active_condition_displays = sorted(
            {c.display for c in active_conditions if c.display is not None}
        )
        active_chronic_domains = sorted(
            {
                c.chronic_domain
                for c in active_conditions
                if c.is_chronic_clinical and c.chronic_domain is not None
            }
        )

        # Latest clinical observations sorted chronologically
        obs_sorted = sorted(
            observations,
            key=lambda o: (o.effective_datetime or o.issued_datetime or "", o.observation_id),
        )

        bp_codes = set(loinc_cfg.get("blood_pressure_panel", ["85354-9"]))
        hba1c_codes = set(loinc_cfg.get("hba1c", ["4548-4"]))
        bmi_codes = set(loinc_cfg.get("bmi", ["39156-5"]))
        egfr_codes = set(loinc_cfg.get("egfr", ["33914-3"]))
        phq2_codes = set(loinc_cfg.get("phq2", ["55758-7", "55757-9"]))

        latest_bp_obs = self._latest_obs(
            obs_sorted,
            bp_codes,
            predicate=lambda o: o.systolic_bp_mmhg is not None and o.diastolic_bp_mmhg is not None,
        )
        latest_hba1c_obs = self._latest_obs(
            obs_sorted, hba1c_codes, predicate=lambda o: o.value_numeric is not None
        )
        latest_bmi_obs = self._latest_obs(
            obs_sorted, bmi_codes, predicate=lambda o: o.value_numeric is not None
        )
        latest_egfr_obs = self._latest_obs(
            obs_sorted, egfr_codes, predicate=lambda o: o.value_numeric is not None
        )
        latest_phq2_obs = self._latest_obs(
            obs_sorted, phq2_codes, predicate=lambda o: o.value_numeric is not None
        )

        latest_systolic = latest_bp_obs.systolic_bp_mmhg if latest_bp_obs else None
        latest_diastolic = latest_bp_obs.diastolic_bp_mmhg if latest_bp_obs else None
        latest_hba1c = latest_hba1c_obs.value_numeric if latest_hba1c_obs else None
        latest_bmi = latest_bmi_obs.value_numeric if latest_bmi_obs else None
        latest_egfr = latest_egfr_obs.value_numeric if latest_egfr_obs else None
        latest_phq2 = latest_phq2_obs.value_numeric if latest_phq2_obs else None

        if latest_bp_obs is None:
            flags.append("MISSING_RECENT_BP")
        if latest_bmi_obs is None:
            flags.append("MISSING_RECENT_BMI")
        if "diabetes" in active_chronic_domains and latest_hba1c_obs is None:
            flags.append("DIABETES_MISSING_HBA1C")

        # Complexity tier derivation from YAML rules
        complexity_tier = self._derive_complexity_tier(active_chronic_domains)

        # Locked 7 CMS eCQM denominator & open care gaps
        valid_ecqm_ids, open_care_gaps = self._evaluate_ecqms(
            patient=patient,
            active_domains=set(active_chronic_domains),
            obs_sorted=obs_sorted,
            latest_bp_obs=latest_bp_obs,
            latest_hba1c_obs=latest_hba1c_obs,
            latest_bmi_obs=latest_bmi_obs,
            latest_phq2_obs=latest_phq2_obs,
        )
        if not valid_ecqm_ids:
            flags.append("NO_VALID_ECQM_DENOMINATORS")

        # Deterministic mandatory_safety_orders & unmeasured_clinical_needs
        mandatory_safety_orders, unmeasured_clinical_needs = self._derive_clinical_indicators(
            active_domains=set(active_chronic_domains),
            latest_systolic=latest_systolic,
            latest_diastolic=latest_diastolic,
            latest_hba1c=latest_hba1c,
        )

        return CanonicalPatientEpisode(
            episode_id=f"ep_{patient.patient_id}",
            patient_id=patient.patient_id,
            reference_date=self._reference_date_str,
            age_years=patient.age_years,
            administrative_gender=patient.administrative_gender,
            birth_sex=patient.birth_sex,
            state=patient.state,
            is_deceased=patient.is_deceased,
            index_encounter_id=index_encounter_id,
            index_encounter_datetime=index_encounter_datetime,
            total_encounter_count=total_encounters,
            ambulatory_encounter_count=len(ambulatory_encounters),
            ed_or_inpatient_count=ed_or_inpatient_count,
            active_condition_count=len(active_conditions),
            chronic_condition_count=len(active_chronic_domains),
            active_chronic_domains=active_chronic_domains,
            active_condition_codes=active_condition_codes,
            active_condition_displays=active_condition_displays,
            latest_systolic_bp_mmhg=latest_systolic,
            latest_diastolic_bp_mmhg=latest_diastolic,
            latest_hba1c_pct=latest_hba1c,
            latest_bmi=latest_bmi,
            latest_egfr=latest_egfr,
            latest_phq2_score=latest_phq2,
            complexity_tier=complexity_tier,
            valid_ecqm_ids=valid_ecqm_ids,
            open_care_gaps=open_care_gaps,
            mandatory_safety_orders=mandatory_safety_orders,
            unmeasured_clinical_needs=unmeasured_clinical_needs,
            source_system=self.source_system,
            source_file=source_file,
            source_bundle_hash=source_bundle_hash,
            data_quality_flags=flags,
        )

    @staticmethod
    def _latest_obs(
        obs_sorted: list[CanonicalObservation],
        target_codes: set[str],
        predicate: Any | None = None,
    ) -> CanonicalObservation | None:
        for obs in reversed(obs_sorted):
            if obs.code in target_codes and (predicate is None or predicate(obs)):
                return obs
        return None

    def _is_obs_within_days(self, obs: CanonicalObservation | None, lookback_days: int) -> bool:
        if obs is None:
            return False
        obs_dt = _parse_iso_datetime(obs.effective_datetime or obs.issued_datetime)
        if obs_dt is None:
            return False
        cutoff = self._reference_dt - timedelta(days=lookback_days)
        return obs_dt >= cutoff

    def _derive_complexity_tier(self, active_chronic_domains: list[str]) -> ComplexityTier:
        rules = self._mapping.get("complexity_tier_rules", {})
        high_acuity_set = set(rules.get("high_acuity_domains", []))
        domain_count = len(active_chronic_domains)
        high_acuity_count = sum(1 for d in active_chronic_domains if d in high_acuity_set)

        high_min_domains = int(rules.get("high_min_chronic_domains", 4))
        high_min_with_acuity = int(rules.get("high_min_domains_with_high_acuity", 2))
        high_min_acuity_only = int(rules.get("high_min_high_acuity_domains", 2))
        mod_min_domains = int(rules.get("moderate_min_chronic_domains", 2))

        if (
            domain_count >= high_min_domains
            or (domain_count >= high_min_with_acuity and high_acuity_count >= 1)
            or high_acuity_count >= high_min_acuity_only
        ):
            return "high"
        if domain_count >= mod_min_domains or high_acuity_count >= 1:
            return "moderate"
        return "low"

    def _evaluate_ecqms(
        self,
        patient: CanonicalPatient,
        active_domains: set[str],
        obs_sorted: list[CanonicalObservation],
        latest_bp_obs: CanonicalObservation | None,
        latest_hba1c_obs: CanonicalObservation | None,
        latest_bmi_obs: CanonicalObservation | None,
        latest_phq2_obs: CanonicalObservation | None,
    ) -> tuple[list[str], list[str]]:
        if patient.age_years is None:
            return [], []

        ecqm_cfg = self._mapping.get("ecqm_rules", {})
        default_lookback = int(ecqm_cfg.get("lookback_days_annual", 365))
        measures_cfg = ecqm_cfg.get("measures", {})
        loinc_cfg = self._mapping.get("observation_loinc", {})

        is_female = (
            patient.administrative_gender == "female"
            or (patient.birth_sex or "").upper() == "F"
        )

        valid_ids: list[str] = []
        open_gaps: list[str] = []

        for ecqm_id, rule in measures_cfg.items():
            if not isinstance(rule, dict):
                continue
            min_age = rule.get("min_age")
            max_age = rule.get("max_age")
            if min_age is not None and patient.age_years < int(min_age):
                continue
            if max_age is not None and patient.age_years > int(max_age):
                continue
            if rule.get("female_only") and not is_female:
                continue
            req_domains = set(rule.get("required_domains", []))
            if req_domains and not req_domains.issubset(active_domains):
                continue

            valid_ids.append(ecqm_id)
            lookback_days = int(rule.get("lookback_days", default_lookback))
            gap_type = rule.get("gap_type")

            is_open = True
            if gap_type == "bmi":
                normal_min = float(rule.get("bmi_normal_min", 18.5))
                normal_max = float(rule.get("bmi_normal_max", 25.0))
                if (
                    self._is_obs_within_days(latest_bmi_obs, lookback_days)
                    and latest_bmi_obs is not None
                    and latest_bmi_obs.value_numeric is not None
                    and normal_min <= latest_bmi_obs.value_numeric < normal_max
                ):
                    is_open = False
            elif gap_type == "phq2":
                pos_thresh = float(rule.get("phq2_positive_threshold", 3.0))
                if (
                    self._is_obs_within_days(latest_phq2_obs, lookback_days)
                    and latest_phq2_obs is not None
                    and latest_phq2_obs.value_numeric is not None
                    and latest_phq2_obs.value_numeric < pos_thresh
                ):
                    is_open = False
            elif gap_type == "blood_pressure":
                sys_max = float(rule.get("systolic_control_max", 139.9))
                dia_max = float(rule.get("diastolic_control_max", 89.9))
                if (
                    self._is_obs_within_days(latest_bp_obs, lookback_days)
                    and latest_bp_obs is not None
                    and latest_bp_obs.systolic_bp_mmhg is not None
                    and latest_bp_obs.diastolic_bp_mmhg is not None
                    and latest_bp_obs.systolic_bp_mmhg <= sys_max
                    and latest_bp_obs.diastolic_bp_mmhg <= dia_max
                ):
                    is_open = False
            elif gap_type == "hba1c":
                poor_thresh = float(rule.get("hba1c_poor_control_threshold", 9.0))
                if (
                    self._is_obs_within_days(latest_hba1c_obs, lookback_days)
                    and latest_hba1c_obs is not None
                    and latest_hba1c_obs.value_numeric is not None
                    and latest_hba1c_obs.value_numeric <= poor_thresh
                ):
                    is_open = False
            elif gap_type in {"colorectal_screening", "breast_screening", "fall_risk_screening"}:
                screening_codes = set(loinc_cfg.get(gap_type, []))
                latest_screen = self._latest_obs(obs_sorted, screening_codes)
                if self._is_obs_within_days(latest_screen, lookback_days):
                    is_open = False

            if is_open:
                open_gaps.append(ecqm_id)

        return valid_ids, open_gaps

    def _derive_clinical_indicators(
        self,
        active_domains: set[str],
        latest_systolic: float | None,
        latest_diastolic: float | None,
        latest_hba1c: float | None,
    ) -> tuple[list[str], list[str]]:
        ind_cfg = self._mapping.get("clinical_indicators", {})
        safety_orders: list[str] = []
        unmeasured_needs: list[str] = []

        for rule in ind_cfg.get("mandatory_safety_orders", []):
            if not isinstance(rule, dict) or not rule.get("indicator_id"):
                continue
            ind_id = str(rule["indicator_id"])
            req_domains = set(rule.get("required_domains", []))
            if req_domains and req_domains.intersection(active_domains):
                safety_orders.append(ind_id)
                continue
            min_sys = rule.get("min_systolic_bp")
            min_dia = rule.get("min_diastolic_bp")
            if (
                (min_sys is not None and latest_systolic is not None and latest_systolic >= float(min_sys))
                or (min_dia is not None and latest_diastolic is not None and latest_diastolic >= float(min_dia))
            ):
                safety_orders.append(ind_id)
                continue
            min_a1c = rule.get("min_hba1c")
            if min_a1c is not None and latest_hba1c is not None and latest_hba1c >= float(min_a1c):
                safety_orders.append(ind_id)

        for rule in ind_cfg.get("unmeasured_clinical_needs", []):
            if not isinstance(rule, dict) or not rule.get("need_id"):
                continue
            req_domains = set(rule.get("required_domains", []))
            if req_domains and req_domains.intersection(active_domains):
                unmeasured_needs.append(str(rule["need_id"]))

        return safety_orders, unmeasured_needs
