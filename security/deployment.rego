package platform

import rego.v1

pod := input.spec.template.spec

deny contains "expected a Deployment with containers" if {
	not valid_deployment
}

valid_deployment if {
	input.kind == "Deployment"
	count(pod.containers) > 0
}

deny contains "require pod runAsNonRoot" if {
	not pod.securityContext.runAsNonRoot == true
}

containers contains c if some c in pod.containers
containers contains c if some c in pod.initContainers

deny contains sprintf("%s must run as non-root", [c.name]) if {
	some c in containers
	c.securityContext.runAsNonRoot == false
}

deny contains sprintf("%s must disable privilege escalation and privileged mode", [c.name]) if {
	some c in containers
	not restricted(c)
}

restricted(c) if {
	c.securityContext.allowPrivilegeEscalation == false
	not c.securityContext.privileged == true
}

deny contains sprintf("%s must use a read-only root filesystem", [c.name]) if {
	some c in containers
	not c.securityContext.readOnlyRootFilesystem == true
}

deny contains sprintf("%s must drop all capabilities without adding any", [c.name]) if {
	some c in containers
	not drops_all(c)
}

drops_all(c) if {
	"ALL" in c.securityContext.capabilities.drop
	count(object.get(c.securityContext.capabilities, "add", [])) == 0
}

deny_prod contains msg if some msg in deny

deny_prod contains "prod orchestrator requires the jwt profile" if {
	not jwt_active
}

jwt_active if {
	some c in pod.containers
	c.name == "app"
	some entry in c.env
	entry.name == "SPRING_PROFILES_ACTIVE"
	"jwt" in split(entry.value, ",")
}
