"""Server-side CVSS assessment using the Red Hat cvss package."""
from decimal import Decimal, InvalidOperation

from cvss import CVSS2, CVSS3, CVSS4
from cvss.exceptions import CVSS2Error, CVSS3Error, CVSS4Error
from django.core.exceptions import ValidationError


# Ordered highest to lowest. The browser uses these same thresholds for previews.
SEVERITY_THRESHOLDS = ((9, "CRT"), (7, "MAJ"), (4, "MIN"), (0.1, "OBS"), (0, "OTHER"))


def assess_vector(vector):
    """Return the version and overall score without changing the stored vector."""
    if vector.startswith("CVSS:4.0/"):
        version, parser, raw = "4.0", CVSS4, vector
    elif vector.startswith(("CVSS:3.0/", "CVSS:3.1/")):
        version, parser, raw = vector[5:8], CVSS3, vector
    elif vector.startswith("CVSS:2.0/"):
        version, parser, raw = "2.0", CVSS2, vector[9:]
    elif vector.startswith(("AV:", "(")) or (":" in vector and not vector.startswith("CVSS:")):
        version, parser, raw = "2.0", CVSS2, vector
    else:
        raise ValidationError("Unsupported CVSS vector version.")
    try:
        scores = parser(raw).scores()
        score = next(value for value in reversed(scores) if value is not None)
    except (CVSS2Error, CVSS3Error, CVSS4Error, ValueError) as exc:
        raise ValidationError("Invalid CVSS vector: %(error)s", params={"error": str(exc)}) from exc
    return version, Decimal(str(score))


def validate_score(score):
    """Validate the manual score without silently rounding invalid input."""
    try:
        value = Decimal(str(score))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Invalid CVSS score.") from exc
    if not value.is_finite() or not 0 <= value <= 10 or value != value.quantize(Decimal("0.1")):
        raise ValidationError("CVSS must be between 0.0 and 10.0 with at most one decimal place.")
    return value.quantize(Decimal("0.1"))


def severity_from_score(score):
    """Classify a validated score according to Oxomium's severity thresholds."""
    for minimum, severity in SEVERITY_THRESHOLDS:
        if score >= Decimal(str(minimum)):
            return severity
    raise ValueError("Score must be non-negative.")


def resolve_assessment(vector, score, severity):
    """Resolve the three assessment modes; a vector takes precedence over a score."""
    if severity == "POS":
        if vector or score is not None:
            raise ValidationError({"severity": "Clear the CVSS vector and score before selecting Positive finding."})
        return None, severity
    if vector:
        try:
            _, score = assess_vector(vector)
        except ValidationError as exc:
            raise ValidationError({"cvss_descriptor": exc.messages}) from exc
    elif score is not None:
        try:
            score = validate_score(score)
        except ValidationError as exc:
            raise ValidationError({"cvss": exc.messages}) from exc
    elif severity == "OTHER":
        score = Decimal("0.0")
    if score is not None:
        return score, severity_from_score(score)
    return None, severity
