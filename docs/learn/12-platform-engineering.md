# Platform engineering: a self-service golden path

Imagine every repair technician having to build a bench, choose tools, write
a safety checklist and invent a ticket system before fixing a single phone.
A platform team provides a standard bench with the right tools and a repeatable
inspection. Product teams spend more time solving customer problems. A golden
path is a supported starting point, not a mandate to use one stack forever.

Large programs use internal developer platforms to reduce duplicated work,
give services clear owners, embed operational and security defaults and make
onboarding measurable. They provide capabilities as a product, with feedback
from developers, versioned templates and a documented escape hatch. A portal
may expose these capabilities; a portal by itself is not a platform. This
milestone uses a self-service CLI rather than standing up a catalog server.

## Follow the golden path

1. Run `python -m developer_platform scaffold` from the lab root. Inputs are a
   lowercase service name ending in `-service`, team owner and hexadecimal
   revision label. The generator validates them and exclusively creates a new
   directory. It cannot overwrite an existing checkout or register a service.
2. `developer_platform/__main__.py` copies the existing aggregate parent POM
   (narrowed to one module), catalog module baseline, layered non-root
   Dockerfile, shared Helm chart, and Deployment OPA policy. Java templates
   under `developer_platform/templates/` become a tiny Spring Boot API and
   regression suite. The kit remains independently buildable after generation.
3. The resulting `service.json` names the owner, lifecycle and data scope.
   `profiles/dev.json` and `profiles/prod.json` use the same candidate
   image reference, ClusterIP, NetworkPolicy and monitoring/SLO baseline.
   Dev uses one replica; the prod-shaped candidate uses an HPA and PDB.
   Both use an intentionally non-resolving registry, `example.invalid`.
   The tag is a revision label supplied by the caller, not proof of an
   immutable image or a verified source-to-image mapping.
4. `developer_platform/scorecard.py` (also copied as `tools/scorecard.py`) checks
   nine static onboarding categories. It fails closed on absent or invalid
   expected files and reports individual deficiencies. It is a quick checklist,
   not a scanner, certification, admission controller or proof that tests pass.
5. `scripts/verify-service.sh` in the generated kit verifies the scorecard,
   runs Maven with three required sample tests and checks zero skips, lints and
   renders both Helm profiles, rejects OPA denials, then builds the image and
   tests its live readiness, liveness, API and request histogram on a loopback
   port with a non-root, read-only container. It removes its own container and uniquely tagged image.
6. The generated `.github/workflows/ci.yml` runs this verification on PRs and
   main pushes. The parent lab's platform-engineering job regenerates a kit
   from its own source and tests it rather than trusting committed sample output.

```text
service + owner + revision
           |
     scaffold CLI  --> local service.json + README + runbook
           |
     isolated service kit: Maven + API + test + Docker + Helm
           |
     static scorecard --> Maven --> Helm/OPA --> live container smoke
           |
     human review (no registry push, cluster apply or production promotion)
```

## Try it

From the repo root, Python 3.12 alone is enough to generate and score.
For full verification use JDK 21, Maven 3.9+, Helm 3, OPA 1.4.2, Docker
and curl on a disposable development machine with dependency access.

```bash
python -m unittest discover -s developer_platform/tests -v
mkdir -p developer-out
python -m developer_platform scaffold --service inquiry-service \
  --owner platform-team --tag 0123456789ab --output developer-out/inquiry
python -m developer_platform score developer-out/inquiry
(cd developer-out/inquiry && bash scripts/verify-service.sh)
```

Choose a different new output directory for another service. The generator
copies a snapshot of the current lab baseline; review later template changes
as ordinary changes to the generated repository, not blind overwrites.
The generated API has no business data, no authentication and no database.
No monitoring cluster is installed, so rendered ServiceMonitor, dashboard
and SLO objects do not prove live Prometheus collection or an SLO.

## What breaks and how to notice

| Symptom | Check |
|---|---|
| Generator refuses input or destination | Fix the slugs/tag and choose a new output. Do not delete another checkout. |
| Scorecard is below 9/9 | Read the failing category and restore the reviewed baseline or justify a new policy. |
| Maven or live API fails | Read the actual test/container logs; do not substitute the scorecard for functional proof. |
| Helm fails or OPA denies | Inspect the rendered manifest and preserve the policy gate. |
| No metrics or SLO data | Check traffic, scrape targets and monitoring CRDs; a rendered chart is not a live monitoring system. |
| Image cannot pull | Replace the placeholder registry through an authorized release workflow; there is no published image or cluster here. |

Track onboarding time, successful first CI runs, template adoption and
developer feedback when the platform serves real teams. Do not invent those
measurements from this synthetic exercise.

## Interview answer

> I built a platform engineering lab where developers request an isolated
> service kit using a service name, owner and revision. It reuses our existing
> Java parent, hardened Dockerfile, Helm chart, telemetry, security policy
> and SLO baseline. A scorecard checks nine onboarding areas, and CI verifies
> an actual generated service with Maven, Helm, OPA and a disposable live
> container. I distinguish static conformance from running evidence and
> keep delivery authorization separate. In a real program I would integrate
> the catalog with ownership and identity, version and support the templates,
> measure developer experience, and require approved registry, runtime and
> release controls before promotion.
