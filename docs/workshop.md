# Workshop: mcp-deploy-intel (1–3 hours)

A hands-on session for platform / SRE engineers. Leave with a reproducible deploy-intelligence pipeline running against your own cluster — one that records every rollout, scores outcomes, and produces AI-synthesised risk briefs before you promote to production.

## Prerequisites

- Docker Desktop (or equivalent)
- `kind`, `kubectl`, `helm`, `uv` installed
- A running kind cluster (or any reachable Kubernetes cluster)
- Optional: an Anthropic API key (or a local Ollama running `qwen2.5:7b`) for the LLM risk-brief module

---

## Module 1 (30 min) — Explore workloads with the query tools

Get familiar with the three K8s query tools against a real cluster.

1. Create a cluster and apply a sample app:

   ```bash
   kind create cluster --name workshop
   kubectl apply -f https://k8s.io/examples/controllers/nginx-deployment.yaml
   kubectl rollout status deployment/nginx-deployment
   ```

2. List all workloads in the default namespace:

   ```bash
   uvx mcp-deploy-intel list-workloads-in-namespace default
   ```

   Notice the table: name, kind, namespace, ready/desired replicas, image, age.

3. Snapshot a single workload in Markdown:

   ```bash
   uvx mcp-deploy-intel get-workload default/Deployment/nginx-deployment --format md
   ```

   Read the output. Observe: container specs, resource requests, liveness/readiness probes, recent K8s events.

4. (Optional — needs Prometheus) Query a metric trend:

   ```bash
   uvx mcp-deploy-intel get-metric-trend \
     'rate(http_requests_total{namespace="default"}[5m])' \
     --window 30m \
     --prom-url http://localhost:9090
   ```

5. Trigger a rolling update and re-run `get-workload` immediately to see the transition state:

   ```bash
   kubectl set image deployment/nginx-deployment nginx=nginx:1.27
   uvx mcp-deploy-intel get-workload default/Deployment/nginx-deployment --format md
   ```

**Checkpoint:** You can describe any workload in your cluster with a single command.

---

## Module 2 (30 min) — Watch rollouts + evaluate outcomes

Run the watcher in the background. Trigger a rollout. Watch the SQLite row appear. Then run the evaluator to score it.

1. Start the watcher in a terminal (ctrl-C to stop):

   ```bash
   deploy-intel watch --namespace default --db-path /tmp/workshop.db
   ```

   You should see: `Watcher started — namespaces=[default]`.

2. In a second terminal, trigger a rollout:

   ```bash
   kubectl set image deployment/nginx-deployment nginx=nginx:1.27-alpine
   ```

   Switch back to the watcher terminal — within a few seconds you'll see a log line:

   ```
   Recorded deploy: default/Deployment/nginx-deployment  rev=3  status=in_progress
   ```

3. Query the history directly:

   ```bash
   deploy-intel get-deploy-history default Deployment nginx-deployment --db-path /tmp/workshop.db
   ```

4. Now start the evaluator to score the outcome (in the second terminal):

   ```bash
   deploy-intel evaluate --db-path /tmp/workshop.db \
     --window-s 120 --interval-s 10 --no-llm
   ```

   Within 2 minutes the deploy row will flip from `in_progress` to `SUCCESS` (or `DEGRADED` if replicas didn't stabilise).

5. Re-query history to confirm the status column changed:

   ```bash
   deploy-intel get-deploy-history default Deployment nginx-deployment --db-path /tmp/workshop.db
   ```

**Checkpoint:** Every rollout is automatically captured in SQLite. The evaluator scores outcomes without any manual intervention.

---

## Module 3 (45 min) — AI risk briefs

Configure an LLM provider and run `risk-brief`. Then swap backends (Anthropic → Ollama) and compare depth.

1. First, run in offline mode (deterministic fallback):

   ```bash
   deploy-intel risk-brief default/Deployment/nginx-deployment \
     --target-image nginx:1.27-alpine \
     --db-path /tmp/workshop.db \
     --no-llm \
     --format md
   ```

   Read the brief. The deterministic fallback uses rule-based risk scoring.

2. Configure Anthropic Claude Sonnet:

   ```bash
   export DEPLOY_INTEL_LLM_PROVIDER=anthropic/claude-sonnet-4-6
   export DEPLOY_INTEL_LLM_API_KEY=sk-ant-...

   deploy-intel risk-brief default/Deployment/nginx-deployment \
     --target-image nginx:1.27-alpine \
     --db-path /tmp/workshop.db \
     --format md
   ```

   Read the LLM-authored brief. Notice: `overall_risk`, `reasons`, `dependency_risks`, `historical_signals`, and `recommendations` are filled with nuanced reasoning.

3. Swap to local Ollama (if available):

   ```bash
   # In a third terminal:
   ollama serve &
   ollama pull qwen2.5:7b

   export DEPLOY_INTEL_LLM_PROVIDER=ollama/qwen2.5:7b
   export DEPLOY_INTEL_LLM_BASE_URL=http://localhost:11434
   unset DEPLOY_INTEL_LLM_API_KEY

   deploy-intel risk-brief default/Deployment/nginx-deployment \
     --target-image nginx:1.27-alpine \
     --db-path /tmp/workshop.db \
     --format md
   ```

4. Compare the two briefs. Discuss: where does the smaller model lose detail? Is the risk verdict still correct? When is a local model "good enough"?

5. Try the MCP surface — start the server, then ask Claude:

   ```bash
   deploy-intel serve-mcp
   # In Claude Desktop: "Give me a risk brief for nginx-deployment in the default namespace"
   ```

**Checkpoint:** You can generate a structured, LLM-authored risk brief for any workload, swap providers at runtime, and access it via MCP without changing client code.

---

## Module 4 (30 min) — Helm install (in-cluster daemon mode)

Install the Helm chart. The watcher and evaluator run as a two-container Deployment sharing a PVC-mounted SQLite database.

1. Clone the repo and install the chart:

   ```bash
   git clone https://github.com/vellankikoti/mcp-deploy-intel.git
   cd mcp-deploy-intel

   helm install deploy-intel ./charts/deploy-intel \
     --namespace deploy-intel --create-namespace \
     --set image.tag=v1.0.0
   ```

2. Watch the pod come up:

   ```bash
   kubectl -n deploy-intel get pods -w
   ```

   You should see a single pod with two containers (`watcher` + `evaluator`), both `Running`.

3. Trigger a rollout on another namespace and watch SQLite populate:

   ```bash
   kubectl set image deployment/nginx-deployment nginx=nginx:1.28 -n default
   ```

   After ~30 seconds, exec into the pod and query:

   ```bash
   kubectl exec -n deploy-intel deploy/deploy-intel -c watcher -- \
     deploy-intel get-deploy-history default Deployment nginx-deployment \
     --db-path /var/lib/deploy-intel/history.db
   ```

4. (Optional) Enable LLM risk briefs in-cluster by creating a Secret and referencing it in values:

   ```bash
   kubectl -n deploy-intel create secret generic llm-api \
     --from-literal=api-key=sk-ant-...

   helm upgrade deploy-intel ./charts/deploy-intel \
     --namespace deploy-intel \
     --set llm.offline=false \
     --set llm.provider=anthropic/claude-sonnet-4-6 \
     --set llm.secretName=llm-api
   ```

5. Inspect the Deployment manifest to see the security context applied to both containers:

   ```bash
   kubectl -n deploy-intel get deployment deploy-intel -o yaml | \
     grep -A 10 securityContext
   ```

   Confirm: `runAsNonRoot: true`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`.

**Checkpoint:** The watcher + evaluator daemon runs in-cluster, captures every rollout, shares a PVC-backed SQLite database, and is ready for production use — non-root, read-only FS, minimal RBAC.
