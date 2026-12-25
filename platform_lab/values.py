"""Generate a standalone values file from an existing environment profile."""

from pathlib import Path
import re

import yaml

ENVIRONMENTS = Path(__file__).resolve().parents[1] / "deploy" / "environments"


def generate(service, env, tag, registry=None, replicas=None, minimum=None, maximum=None):
    if not re.fullmatch(r"[0-9a-f]{8,40}", tag):
        raise ValueError("tag must be a lowercase Git SHA (8–40 hexadecimal characters)")
    values = yaml.safe_load((ENVIRONMENTS / env / f"{service}.yaml").read_text())
    if values["image"]["repository"] != service:
        raise ValueError("image repository does not match service")
    values["image"]["tag"] = tag
    if registry is not None:
        host_pattern = r"[a-z0-9]+(?:[.-][a-z0-9]+)*(?::[0-9]{1,5})?"
        path_pattern = r"(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
        if not re.fullmatch(host_pattern + path_pattern, registry):
            raise ValueError("expected a registry host with optional port and path, without a URL scheme")
        host = registry.split("/")[0]
        if ":" in host and not 1 <= int(host.split(":")[1]) <= 65535:
            raise ValueError("invalid registry port")
        values["image"]["registry"] = registry

    scaling = values["autoscaling"]
    if scaling["enabled"]:
        if replicas is not None:
            raise ValueError("autoscaling is enabled, use --min-replicas and --max-replicas")
        if minimum is not None:
            scaling["minReplicas"] = minimum
        if maximum is not None:
            scaling["maxReplicas"] = maximum
        if not 1 <= scaling["minReplicas"] <= scaling["maxReplicas"]:
            raise ValueError("expected 1 <= min-replicas <= max-replicas")
    else:
        if minimum is not None or maximum is not None:
            raise ValueError("autoscaling is disabled, use --replicas")
        if replicas is not None:
            if replicas < 1:
                raise ValueError("replicas must be positive")
            values["replicaCount"] = replicas
    return values


class ValuesDumper(yaml.SafeDumper):
    """Quote strings so Helm cannot turn a SHA such as 1234e567 into a number."""


def represent_string(dumper, value):
    style = '"' if value[:1].isdigit() else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


ValuesDumper.add_representer(str, represent_string)


def render(values):
    return yaml.dump(values, Dumper=ValuesDumper, sort_keys=False)
