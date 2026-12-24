"""Run from the repository root with python -m platform_lab."""

import argparse
import json
import re
import subprocess
import sys

import yaml

from . import health, values


def label(name):
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name):
        raise argparse.ArgumentTypeError("expected a Kubernetes DNS label of up to 63 characters")
    return name


def main():
    parser = argparse.ArgumentParser(prog="python -m platform_lab", description="Platform lab operations")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("health", help="check a Deployment and its pods")
    check.add_argument("--namespace", "-n", required=True, type=label)
    check.add_argument("--service", required=True, type=label, help="Deployment name and app.kubernetes.io/name")
    source = check.add_mutually_exclusive_group()
    source.add_argument("--context", help="kubectl context (defaults to current)")
    source.add_argument("--stdin", action="store_true", help="read kubectl JSON from standard input")
    check.add_argument("--json", action="store_true", help="emit a JSON report")

    generate = commands.add_parser("values", help="print Helm values to stdout")
    generate.add_argument("--service", required=True, choices=["catalog-service", "orchestrator-service"])
    generate.add_argument("--env", required=True, choices=["dev", "prod"])
    generate.add_argument("--tag", required=True, help="image commit tag")
    generate.add_argument("--registry", help="registry host with optional port and path")
    generate.add_argument("--replicas", type=int)
    generate.add_argument("--min-replicas", type=int)
    generate.add_argument("--max-replicas", type=int)
    args = parser.parse_args()
    try:
        if args.command == "values":
            profile = values.generate(args.service, args.env, args.tag, args.registry,
                                      args.replicas, args.min_replicas, args.max_replicas)
            sys.stdout.write(values.render(profile))
            return 0

        resources = health.read_resources(args.namespace, args.service, args.context, args.stdin)
        report = health.assess(resources, args.namespace, args.service)
        if args.json:
            print(json.dumps(report))
        else:
            health.display(report)
        return 0 if report["healthy"] else 1
    except (OSError, ValueError, yaml.YAMLError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    except (KeyError, TypeError, AttributeError) as exc:
        parser.error(f"malformed input: {exc}")


if __name__ == "__main__":
    sys.exit(main())
