package platform_test

import data.platform
import rego.v1

test_missing_spec_fails_closed if {
	violations := platform.deny with input as {}
	count(violations) == 2
}

test_privileged_init_container if {
	bad := {"name": "setup", "securityContext": {"privileged": true, "allowPrivilegeEscalation": false}}
	violations := platform.deny with input as {"spec": {"template": {"spec": {"initContainers": [bad]}}}}
	"setup must disable privilege escalation and privileged mode" in violations
}

test_missing_controls if {
	bad := {"name": "app", "securityContext": {"runAsNonRoot": false}}
	violations := platform.deny with input as {"kind": "Deployment", "spec": {"template": {"spec": {"containers": [bad]}}}}
	"app must run as non-root" in violations
	"app must disable privilege escalation and privileged mode" in violations
	"app must use a read-only root filesystem" in violations
	"app must drop all capabilities without adding any" in violations
}

test_prod_missing_jwt if {
	violations := platform.deny_prod with input as {}
	"prod orchestrator requires the jwt profile" in violations
}

test_added_capability_rejected if {
	c := {"securityContext": {"capabilities": {"drop": ["ALL"], "add": ["SYS_ADMIN"]}}}
	not platform.drops_all(c)
}

test_prod_profile_requires_exact_name if {
	app := {"name": "app", "env": [{"name": "SPRING_PROFILES_ACTIVE", "value": "postgres,nojwt"}]}
	violations := platform.deny_prod with input as {"spec": {"template": {"spec": {"containers": [app]}}}}
	"prod orchestrator requires the jwt profile" in violations
}
