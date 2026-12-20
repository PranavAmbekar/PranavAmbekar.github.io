# From First Commit to Production With Zero Downtime: a Complete Pipeline You Can Run Yourself

*By Pranav Ambekar, Cloud & Platform Engineer*

---

![The pipeline at a glance](01-pipeline-overview.png)

## The short version

For anyone who wants the outcome rather than the YAML:

- **Every change takes the same path.** Code is checked automatically,
  packaged once, and released to users in small steps. Production needs a
  person to approve a pull request, and that approval is recorded.
- **Releases don't cause outages.** In testing, a full release served more
  than 2,400 requests while it ran, and **not one failed**.
- **Bad releases undo themselves.** In a local test cluster, a test build with injected errors reached only
  a quarter of the traffic, was detected by its own metrics and was **rolled
  back automatically in about a minute**, with no one watching.
- **No cloud keys sit in the CI system.** Each job gets short-lived access to
  exactly what it needs.
- **Problems reach a person with instructions.** Alerts are based on the
  service's availability target, go to Slack, and link to a runbook that says
  what to do.

The rest of this post is the engineering: how each piece works, why it's
built that way, what I measured, and three bugs I found before they could
reach production.

---

Most CI/CD tutorials stop at "and then it deploys". The interesting parts come
after that line: what happens to the requests in flight when a pod is replaced,
who decides that a new version is bad, how fast traffic goes back, and who gets
told.

I've spent nearly six years on the infrastructure side: Kubernetes, AWS,
observability, on-call. For this post I built the whole path from scratch, the
way I'd build it for a real team, and then tried to break it. Every piece is
open source:

**https://github.com/PranavAmbekar/cloud-native/tree/main/projects/commit-to-prod**

The stack:

- **Application:** a small Python (FastAPI) service
- **CI:** GitHub Actions on **self-hosted runners in AWS**
- **Infrastructure:** **Terraform** (VPC, EKS, ECR, runners, IAM)
- **Delivery:** **Argo CD** (GitOps) and **Argo Rollouts** (canary releases)
- **Runtime:** **Kubernetes** on EKS
- **Observability:** Prometheus, Grafana, Alertmanager with SLO burn-rate alerts

---

## The big picture

```
 PR ──▶ GitHub Actions (self-hosted runner on EC2 spot)
         lint · test · build · scan · validate manifests · terraform plan
 merge ──▶ build once ▶ scan ▶ push ECR :<git sha> ▶ sign
         ▶ commit "staging tag = <sha>" to git
 Argo CD ──▶ sees the commit ▶ Argo Rollouts canary in staging
         ▶ Prometheus analysis passes
 "promote" PR (human review) ──▶ merge ▶ canary in prod ▶ 100%
         ...or the analysis fails ▶ automatic rollback ▶ Slack alert
```

The rule behind the whole design: **CI never touches the cluster.** CI's only
output is an image in a registry and a commit in git. Argo CD, running inside
the cluster, pulls the change. Cluster credentials never leave the cluster,
and rolling back is `git revert`.

---

## 1. The application

I wanted something that looks like a real service, not a "hello world": an
HTML page, a JSON API, health checks and metrics.

**AI Pulse** is a page that explains what AI is, how it's changing the world,
and why running it is mostly a compute problem. It also has a small API that
estimates how much GPU memory a model needs:

```bash
curl -X POST /api/v1/compute/estimate -d '{"model":"llama-3.1-70b"}'
# {"weights_gb":131.5,"kv_cache_gb":20.0,"total_gb":166.65,"gpus_needed":3, ...}
```

What matters for the pipeline:

- `/healthz` (liveness) and `/readyz` (readiness) are separate endpoints
- `/metrics` exposes request counts and latency histograms per route
- the image is multi-stage, runs as a non-root user with a read-only root filesystem
- a `FAULT_ERROR_RATE` switch makes a share of API calls fail, so I could deploy
  a bad test build to the local cluster and watch the rollback

![The GPU estimator in AI Pulse](05-app-gpu-estimator.png)

---

## 2. CI on self-hosted runners in AWS

The runners are EC2 spot instances in an Auto Scaling group, built by Terraform.

**Why not run them inside the Kubernetes cluster?** Two reasons. The runners
run the Terraform that *creates* the cluster, so they have to exist first. And
I don't want CI jobs sharing nodes with production.

Each runner is **ephemeral**. It registers with GitHub, takes exactly one job,
deregisters, and starts over. No job ever sees the previous job's files. The
instances have no SSH (Session Manager only), allow only IMDSv2, and scale to
zero at night.

One thing that's easy to miss on a **public** repo: a pull request from a fork
runs the fork author's code. On a self-hosted runner, that code runs inside
your AWS network. So fork PRs are sent to GitHub-hosted runners:

```yaml
runs-on: ${{ github.event.pull_request.head.repo.fork && 'ubuntu-latest'
          || fromJSON('["self-hosted","aws","linux","x64"]') }}
```

Every PR gets lint and tests, an image build with a Trivy scan, `helm lint`
and kubeconform for every environment, and `terraform validate`. Terraform PRs
also get a `plan` posted as a comment.

Every third-party action is pinned to a commit SHA, not a tag. A tag can be
moved to point at different code; a SHA can't.

---

## 3. No AWS keys in GitHub

GitHub Actions can prove who it is to AWS with OIDC. I created three IAM roles,
and each one trusts a single, specific identity:

- **`ci`**: only jobs on `main`. It can push to one ECR repository, nothing else.
- **`tf-plan`**: only pull requests. Read-only.
- **`tf-apply`**: only jobs in the `production` environment. It can change infrastructure.

The `production` environment requires a reviewer. So nobody can apply
infrastructure without someone approving, and the approval is recorded in
GitHub.

---

## 4. Images: build once, tag with the commit, sign

- Tag = git SHA. The ECR repository is **immutable**, so a tag always means
  the same bytes. There is no `latest` anywhere; the Helm chart refuses to
  render without a tag.
- The image is scanned before it's pushed, and the build fails on critical vulnerabilities.
- It's signed with **cosign** in keyless mode. The signature says "built by
  this workflow in this repo", and no key has to be stored anywhere.

The image built for staging is the exact image that goes to prod. Promotion
changes a tag in a values file. Nothing is rebuilt.

---

## 5. Infrastructure with Terraform

`terraform/bootstrap` runs once, by hand: an S3 bucket for state (with S3's
native locking, so no DynamoDB table) and the OIDC roles.

`terraform/envs/prod` builds:

- a VPC across 3 availability zones
- EKS with a spot managed node group spread over several instance types
- ECR, EKS Pod Identity for the AWS Load Balancer Controller and the EBS CSI driver
- the runner fleet
- Argo CD, plus **one** root Application

Terraform stops there. Everything that runs inside the cluster (the load
balancer controller, Argo Rollouts, the monitoring stack, the app) is an Argo
CD Application in git. That keeps a clean line between infrastructure and what
runs on it.

---

## 6. Zero downtime is a chain, not a setting

People often say "we use rolling updates, so we have zero downtime". A rolling
update only promises that some pods stay up. Requests can still fail at four
points, and each needs its own fix.

**A new pod gets traffic before it's ready.**
A startup probe protects slow boots, and a readiness probe gates the Service.
On EKS, a *pod readiness gate* means the pod only counts as Ready once the
**load balancer** reports it healthy.

**An old pod dies while requests are still on their way to it.**
When a pod is deleted, the SIGTERM and the endpoint removal happen at the same
time, and the endpoint removal is slower. So the pod gets a `preStop` sleep of
15 s and keeps serving while the load balancer catches up. Then uvicorn drains
in-flight requests for up to 20 s. The grace period is 45 s, so the pod is
never killed mid-request.

**Capacity drops during the rollout.**
`maxUnavailable: 0` (new pods start before old ones stop), a
PodDisruptionBudget, and spreading pods across zones and nodes.

**The new version is simply broken.**
None of the above helps here. A rolling update will move 100% of pods onto a
build that returns 500s. That's what the canary is for.

---

## 7. Canary releases that roll themselves back

Argo Rollouts replaces the Deployment. Traffic moves in steps, 10% → 25% → 50%
→ 100%, and an AnalysisTemplate checks Prometheus every 30 s:

```yaml
successCondition: result[0] >= 0.99   # share of non-5xx responses
query: |
  sum(rate(http_requests_total{rollouts_pod_template_hash="{{args.canary-hash}}",
      status!~"5.."}[1m]))
  / sum(rate(http_requests_total{rollouts_pod_template_hash="{{args.canary-hash}}"}[1m]))
```

The key detail is `rollouts_pod_template_hash`: the analysis looks **only at
the canary pods**. If you measure the whole service, a broken canary on 10% of
traffic hides behind 90% healthy traffic.

![A canary in progress: v4 takes 25% of traffic while v2 stays stable](02-canary-in-progress.png)

On AWS, the ALB splits traffic by weight between two target groups, so 10%
means 10% of requests. Staging also runs a small traffic generator, so the
analysis always has data, even when nobody is using the site.

---

## 8. Alerts people can act on

The service has an SLO: **99.9% of requests succeed over 30 days.** Instead of
"error rate > 1% for 5 minutes", the alerts follow the burn-rate method from
the Google SRE workbook:

- **Fast burn** (critical): 14.4× the allowed rate over 1 h *and* 5 m. At that
  speed, the month's error budget is gone in about two days.
- **Slow burn** (warning): 6× over 6 h *and* 30 m.

There are also alerts for no ready pods, crash loops, high latency, and an
aborted rollout. Alertmanager sends critical alerts and warnings to different
Slack channels. Every alert links to a section of the runbook in the repo.

---

## 9. I tried to break it

All of this runs on a laptop with `kind`, for free: `./local/demo.sh`. The
numbers below come from a real run (3 nodes, 4 replicas).

**Good release (v1 → v2).** A probe called the service every 50 ms during the
whole rollout. The canary went 25% → 50% → 100% in 2 minutes 16 seconds.
**0 failed requests out of more than 2,400.** The analysis measured 100%
success and a p95 of about 5 ms, on the canary pods only.

**Bad test build (30% of API calls fail).** The analysis measured 75%,
73% and 76% success against a 99% bar. After the third failed check, Argo
Rollouts **aborted on its own, 62 seconds after the release started**, and
traffic went back to the stable version. 65 of about 5,300 requests failed in
that window, all on the one canary pod. The rollback alert fired. I ran it a
second time for the screenshots below: 74%, 70%, 69%, aborted again.

![Argo Rollouts analysis: three failed measurements, then the automatic abort](03-analysis-failed-rollback.png)

In Grafana, the error spike shows up on the canary's pod-template hash only,
while the stable version stays at 0%:

![Grafana: 5xx ratio per version during the broken canary](04-grafana-canary-errors.png)

(The availability and error-budget tiles are red because this cluster was an
hour old and I had just run two failure tests against it. On a 30-day window, that
budget is tiny.)

**Revert in git.** The rollout returned to Healthy straight away, because the
stable version had never been scaled down.

### Three bugs I caught before production did

This is the part I'd want a reader to take away. All three passed `helm lint`,
schema validation and `terraform validate`.

1. **The first deploy produced no pods.** I had set `scaleDownDelaySeconds`
   on the canary. It's valid with ALB traffic routing, but not for the plain
   replica-based canary I use locally. Argo Rollouts marked the Rollout
   `InvalidSpec` and created nothing. `helm install` still reported success.
2. **The rollback alert could never fire.** I wrote
   `rollout_info{namespace="ai-pulse",phase="Aborted"}`. In reality, the
   controller exports the rollout's namespace as `exported_namespace`, and the
   phase is called `Abort`. The query was valid PromQL and matched nothing.
   That's the most dangerous kind of alert: it looks fine and stays silent
   forever.
3. **On AWS, no load balancer would ever have been created.** This one I
   found by reading the upstream source instead of running it. The EKS
   Terraform module sets the node metadata hop limit to 1, which is a good
   security default. But the AWS Load Balancer Controller discovers its VPC
   and region from instance metadata, and with a hop limit of 1 its pods
   can't reach it. Without those values set explicitly, it fails to start and
   no ALB is ever created. The fix: Terraform installs the controller and
   passes `vpcId` and `region`, which it already knows.

And a fourth, caught by the pipeline itself on its very first run on GitHub:
the image scan **failed the build**. The FastAPI version I had pinned pulled
in a Starlette release with three HIGH-severity CVEs (one is a denial of
service through crafted `Range` headers). The tests were green and the app
worked fine. Only the scan saw it. I upgraded the dependencies, the scan came
back clean, and that is exactly the job a gate in CI should do.

The fix for all of these is the same habit: test failures in a safe environment before production
does it for you, and **check that the alert actually fires**, not just that
the rule loads.

---

## 10. What it costs

On AWS in Mumbai, running 24×7, it comes to roughly **$190–215 a month**: EKS
control plane $73, spot workers, one NAT gateway, an ALB, and the runner
scaled down at night. For a demo, apply it, record it, and `terraform destroy`
the same day for a few dollars. Keep the Kubernetes version in EKS *standard*
support. Extended support costs six times as much per cluster-hour.

---

## What I'd add for a real team

- Separate clusters (and AWS accounts) for staging and prod. They share a
  cluster here to keep the cost down.
- External Secrets for the Slack webhook and other secrets.
- An admission policy that only allows images signed by this workflow.
- Backward-compatible database migrations (expand, deploy, contract). During a
  canary, two versions run at the same time.

---

The full code, the setup guide, the runbook and the local demo are at
**https://github.com/PranavAmbekar/cloud-native/tree/main/projects/commit-to-prod**. Run `./local/demo.sh bad` and
watch a bad build roll itself back.

If you run deployments for a living: what's the one check you'd add before
trusting a pipeline with production?
