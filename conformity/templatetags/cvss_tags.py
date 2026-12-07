"""Reuse the installed Red Hat CVSS definitions rather than duplicating them."""
from django import template
from cvss import constants2, constants3, constants4

register = template.Library()


@register.simple_tag
def cvss_definitions():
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
