"""Reuse the installed Red Hat CVSS definitions rather than duplicating them."""
from django import template
from cvss import constants2, constants3, constants4

from conformity.services.finding_assessment import SEVERITY_THRESHOLDS

register = template.Library()

# Presentation only: shared by saved and live badges.
BADGE_STYLES = {
    "CRT": {"label": "Critical", "classes": "text-bg-dark", "show_score": True},
    "MAJ": {"label": "Major", "classes": "text-bg-danger", "show_score": True},
    "MIN": {"label": "Minor", "classes": "text-bg-warning", "show_score": True},
    "OBS": {"label": "Opportunity", "classes": "text-bg-info", "show_score": True},
    "OTHER": {"label": "Other", "classes": "text-bg-light text-dark border", "show_score": False},
    "POS": {"label": "Positive", "classes": "text-bg-success", "show_score": False},
}


@register.simple_tag
def assessment_definitions():
    """Expose the server's severity thresholds and badge styles to JavaScript."""
    return {"thresholds": SEVERITY_THRESHOLDS, "badges": BADGE_STYLES}


@register.simple_tag
def cvss_badge_style(severity):
    """Return the shared presentation for a saved severity."""
    return BADGE_STYLES.get(severity)



@register.simple_tag
def cvss_definitions():
    """Build the editor schema from the installed library's metric constants."""
    groups = {
        "2.0": [
            ("Base metrics — Exploitability", "AV AC Au"),
            ("Base metrics — Impact", "C I A"),
            ("Temporal metrics", "E RL RC"),
            ("Environmental metrics", "CDP TD CR IR AR"),
        ],
        "3.1": [
            ("Base metrics — Exploitability", "AV AC PR UI S"),
            ("Base metrics — Impact", "C I A"),
            ("Temporal metrics", "E RL RC"),
            ("Environmental metrics", "CR IR AR MAV MAC MPR MUI MS MC MI MA"),
        ],
        "4.0": [
            ("Base metrics — Exploitability", "AV AC AT PR UI"),
            ("Base metrics — Vulnerable system impact", "VC VI VA"),
            ("Base metrics — Subsequent system impact", "SC SI SA"),
            ("Threat metrics", "E"),
            ("Environmental metrics", "CR IR AR MAV MAC MAT MPR MUI MVC MVI MVA MSC MSI MSA"),
            ("Supplemental metrics", "S AU R V RE U"),
        ],
    }
    result = {}
    for version, constants in (("2.0", constants2), ("3.1", constants3), ("4.0", constants4)):
        result[version] = {
            "groups": [{"name": name, "keys": keys.split()} for name, keys in groups[version]],
            "metrics": {
                key: {
                    "name": name,
                    "values": dict(constants.METRICS_VALUE_NAMES[key]),
                    "required": key in constants.METRICS_MANDATORY,
                }
                for key, name in constants.METRICS_ABBREVIATIONS.items()
            },
        }
    result["3.0"] = result["3.1"]
    return result
