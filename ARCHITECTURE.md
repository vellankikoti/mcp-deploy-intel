# mcp-deploy-intel: Complete Technical Architecture

---

## System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            MCP CLIENT (Claude)                              │
│                     or CLI / Web UI / Programmatic API                      │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 │
                    ┌────────────┴────────────┐
                    │                         │
         ┌──────────▼──────────┐  ┌──────────▼──────────┐
         │  DIRECT PATH        │  │    AI PATH          │
         │  Query Router       │  │  (HTTP to Backend)  │
         │  (~200ms)           │  │  + MCP Tool Server  │
         │                     │  │  (~3-5s)            │
         └────────┬────────────┘  └──────────┬──────────┘
                  │                          │
      ┌───────────▼────────────────────────┬─▼───────────────┐
      │                                     │                │
      │  GO BACKEND (Port 8080)            │ PYTHON FASTMCP │
      │  ┌─────────────────────────────┐   │ (Stdio/TCP)    │
      │  │ Query Classifier            │   │                │
      │  │ - Tokenizes request         │   │ ┌────────────┐ │
      │  │ - Checks if direct or AI    │   │ │ MCP Tools  │ │
      │  │ - Routes accordingly        │   │ │ (25 total) │ │
      │  └──────────┬────────────────┬─┘   │ └────────────┘ │
      │             │                │     │                │
      │  ┌──────────▼──┐  ┌─────────▼──┐  │ ┌────────────┐ │
      │  │ Direct Path │  │ AI Path    │  │ │ HTTP Call  │ │
      │  │ Handlers    │  │ Handler    │  │ │ to Backend │ │
      │  │ (5 routes)  │  │ (MCP calls)│  │ └────────────┘ │
      │  └──────┬──────┘  └─────┬──────┘  │                │
      │         │                │        │                │
      │  ┌──────▼───────────────▼──┐     │                │
      │  │  Data Layer             │     │                │
      │  │  - K8s API client       │     │                │
      │  │  - Prometheus client    │     │                │
      │  │  - SQLite client        │     │                │
      │  └──────┬───────────────┬──┘     │                │
      └─────────┼───────────────┼─────────┘                │
                │               │                          │
      ┌─────────▼──┐ ┌─────────▼──┐ ┌──────────────────┐ │
      │ K8s API    │ │ Prometheus │ │   SQLite         │ │
      │ :6443      │ │ :9090      │ │   deployments.db ││
      │            │ │            │ │                  │ │
      │ Cluster    │ │ Metrics    │ │ Deployment       │ │
      │ state      │ │ time-series│ │ history &        │ │
      │ Nodes      │ │ Labels:    │ │ patterns         │ │
      │ Pods       │ │ - service  │ │                  │ │
      │ PVCs       │ │ - pod      │ │ Tables:          │ │
      │ Replicas   │ │ - node     │ │ - deployments    │ │
      │            │ │ - le       │ │ - rollbacks      │ │
      │            │ │ - method   │ │ - pre_snapshots  │ │
      │            │ │            │ │ - post_snapshots │ │
      │            │ │ Queries:   │ │                  │ │
      │            │ │ - CPU/mem  │ │                  │ │
      │            │ │ - load     │ │                  │ │
      │            │ │ - errors   │ │                  │ │
      │            │ │ - latency  │ │                  │ │
      │            │ │ - rates    │ │                  │ │
      └────────────┘ └────────────┘ └──────────────────┘ │
                                                          │
                                                          │
      DEMO CLUSTER: kind (6 services, 3 nodes)           │
      ┌────────────────────────────────────────┐          │
      │  payment-service (3 replicas)          │          │
      │  inventory-service (4 replicas)        │          │
      │  fraud-detection-service (2 replicas)  │          │
      │  notification-service (3 replicas)     │          │
      │  checkout-service (2 replicas)         │          │
      │  analytics-service (1 replica)         │          │
      │                                        │          │
      │  Prometheus scraping all metrics       │          │
      │  + synthetic 7-day history             │          │
      └────────────────────────────────────────┘          │
                                                           │
                      ┌──────────────────────────────────┐ │
                      │ CLAUDE MCP CLIENT                │ │
                      │ (Invokes tools via MCP protocol)│─┘
                      │                                  │
                      │ Gets outputs:                    │
                      │ - Risk briefs (JSON)             │
                      │ - Comparisons                    │
                      │ - Recommendations                │
                      └──────────────────────────────────┘
```

---

## Hybrid Engine: Query Classification Rules

The Go backend classifier decides whether each query is:
- **DIRECT**: Can be answered by single data source lookup (~50-200ms)
- **AI**: Requires cross-source reasoning via MCP (~2-5s)

### Classification Decision Tree

```
INPUT: User query
│
├─ TOKENIZE & EXTRACT
│  └─ Service name, version, metric type, time range, comparison flags
│
├─ CHECK: Is query asking for CURRENT/RECENT data from one source?
│  │
│  ├─ "What's the [metric] for [service]?" → DIRECT (Prometheus)
│  │  Examples:
│  │  - "What's the error rate for payment-service?"
│  │  - "CPU usage of inventory-service?"
│  │  - "P99 latency for fraud-detection?"
│  │  Match: metric_query_pattern
│  │  Backend: Query Prometheus, return time-series
│  │
│  ├─ "What's the replica count / deployment status of [service]?" → DIRECT (K8s)
│  │  Examples:
│  │  - "How many replicas of payment-service?"
│  │  - "Deployment status of checkout-service?"
│  │  - "Current image version?"
│  │  Match: k8s_state_pattern
│  │  Backend: Query K8s API, return status
│  │
│  ├─ "Show me the [last N] deployments / rollbacks of [service]?" → DIRECT (SQLite)
│  │  Examples:
│  │  - "Last 5 deployments of payment-service?"
│  │  - "When was the last rollback?"
│  │  - "Deployment history for the past month?"
│  │  Match: history_query_pattern
│  │  Backend: Query SQLite, return table
│  │
│  ├─ "What's the [resource type] headroom on [node]?" → DIRECT (K8s + Prometheus)
│  │  Examples:
│  │  - "CPU headroom on worker-1?"
│  │  - "Memory available on worker-2?"
│  │  - "Disk space on any worker?"
│  │  Match: resource_headroom_pattern
│  │  Backend: Query K8s nodes + Prometheus node metrics
│  │
│  └─ "Show me services that call [service] / that [service] calls" → DIRECT (SQLite dependency graph)
│     Examples:
│     - "What services call payment-service?"
│     - "Dependencies of inventory-service?"
│     - "Who depends on me?"
│     Match: dependency_static_pattern
│     Backend: Query SQLite dependency cache (built from Prometheus inter-service metrics)
│
└─ Otherwise → AI (requires reasoning)
   Examples:
   │
   ├─ "I'm deploying payment-service v2.4.0. What should I worry about?"
   │  → Needs: current cluster state + deployment history + current load + dependency health
   │  → AI synthesizes into risk brief
   │
   ├─ "Why did the last payment-service deployment rollback?"
   │  → Needs: deployment record + error rate history + dependency health at rollback time
   │  → AI reasons about cause + recommendation
   │
   ├─ "Will deploying payment-service cascade-fail downstream?"
   │  → Needs: current dependency loads + payment-service traffic pattern history
   │  → AI predicts impact
   │
   ├─ "Should I deploy payment-service before or after inventory-service?"
   │  → Needs: both services' histories + resource constraints + dependency graph
   │  → AI recommends ordering
   │
   └─ "Compare this deployment risk to the last payment-service deployment"
      → Needs: current metrics snapshot + past metrics snapshot + historical patterns
      → AI produces structured comparison
```

### Classification Pseudocode (Go Backend)

```go
// In go/internal/router/classifier.go

type QueryClassification struct {
    QueryType    string // "direct" or "ai"
    SubType      string // e.g., "metric_query", "k8s_state", "deployment_history"
    Service      string // extracted service name
    Metric       string // if applicable
    TimeRange    string // if applicable
    Comparison   bool   // if comparing two states
    Confidence   float64 // classification confidence [0, 1]
}

func (r *Router) ClassifyQuery(ctx context.Context, rawQuery string) (*QueryClassification, error) {
    // Step 1: Normalize & tokenize
    normalized := strings.ToLower(strings.TrimSpace(rawQuery))
    tokens := strings.Fields(normalized)
    
    // Step 2: Extract entities
    service, serviceIdx := extractServiceName(tokens)
    metric := extractMetricType(tokens)
    timeRange := extractTimeRange(tokens)
    isComparison := strings.Contains(normalized, "compare") || 
                   strings.Contains(normalized, "vs") ||
                   strings.Contains(normalized, "versus")
    
    // Step 3: Pattern matching (in priority order)
    
    // Pattern 1: Metric query
    // Matches: "error rate", "cpu", "memory", "latency", "requests/sec"
    if isMetricQuery(normalized, metric) {
        return &QueryClassification{
            QueryType:  "direct",
            SubType:    "metric_query",
            Service:    service,
            Metric:     metric,
            TimeRange:  timeRange,
            Confidence: 0.99,
        }, nil
    }
    
    // Pattern 2: K8s state query
    // Matches: "replicas", "deployment status", "image", "pod count"
    if isK8sStateQuery(normalized) {
        return &QueryClassification{
            QueryType:  "direct",
            SubType:    "k8s_state",
            Service:    service,
            Confidence: 0.98,
        }, nil
    }
    
    // Pattern 3: Deployment history query
    // Matches: "last deployments", "rollbacks", "history"
    if isDeploymentHistoryQuery(normalized) && !isComparison {
        limit := extractLimit(tokens, 10) // default 10
        return &QueryClassification{
            QueryType:  "direct",
            SubType:    "deployment_history",
            Service:    service,
            TimeRange:  timeRange,
            Confidence: 0.97,
        }, nil
    }
    
    // Pattern 4: Resource headroom query
    // Matches: "headroom", "available", "free", "capacity"
    if isResourceHeadroomQuery(normalized) {
        resourceType := extractResourceType(tokens) // "cpu", "memory", "disk"
        nodeName := extractNodeName(tokens)
        return &QueryClassification{
            QueryType:  "direct",
            SubType:    "resource_headroom",
            Service:    resourceType,
            Confidence: 0.96,
        }, nil
    }
    
    // Pattern 5: Dependency static query
    // Matches: "who calls", "dependencies", "depends on"
    if isDependencyStaticQuery(normalized) {
        return &QueryClassification{
            QueryType:  "direct",
            SubType:    "dependency_static",
            Service:    service,
            Confidence: 0.95,
        }, nil
    }
    
    // Default: AI query (requires reasoning)
    // Covers: risk analysis, comparisons, predictions, "what-if"
    return &QueryClassification{
        QueryType:  "ai",
        SubType:    determineAISubType(normalized),
        Service:    service,
        Comparison: isComparison,
        Confidence: 0.85,
    }, nil
}

// Helper functions
func isMetricQuery(query string, metric string) bool {
    metricPatterns := []string{
        "error rate", "error", "cpu", "memory", "memory usage",
        "latency", "p99", "p95", "throughput", "requests/sec",
        "rate limit", "qps", "load", "traffic",
    }
    return metric != "" || containsAny(query, metricPatterns)
}

func isK8sStateQuery(query string) bool {
    k8sPatterns := []string{
        "replicas", "replica count", "pod count", "pods",
        "deployment status", "image", "version", "running",
        "status", "ready", "available",
    }
    return containsAny(query, k8sPatterns) &&
           !strings.Contains(query, "history") &&
           !strings.Contains(query, "last")
}

func isDeploymentHistoryQuery(query string) bool {
    historyPatterns := []string{
        "history", "last", "recent", "deployments",
        "rollback", "rollbacks", "past",
    }
    return containsAny(query, historyPatterns)
}

func isResourceHeadroomQuery(query string) bool {
    headroomPatterns := []string{
        "headroom", "available", "free", "capacity",
        "utilization", "usage",
    }
    return containsAny(query, headroomPatterns)
}

func isDependencyStaticQuery(query string) bool {
    depPatterns := []string{
        "who calls", "who depends", "dependencies",
        "depends on", "calls", "callers",
    }
    return containsAny(query, depPatterns)
}

func determineAISubType(query string) string {
    if strings.Contains(query, "compare") {
        return "comparison"
    }
    if strings.Contains(query, "risk") || strings.Contains(query, "worry") {
        return "risk_analysis"
    }
    if strings.Contains(query, "why") {
        return "root_cause"
    }
    if strings.Contains(query, "should i deploy") || strings.Contains(query, "ready to deploy") {
        return "deployment_readiness"
    }
    if strings.Contains(query, "cascade") || strings.Contains(query, "downstream") {
        return "impact_prediction"
    }
    return "general_reasoning"
}

// Utility
func containsAny(s string, patterns []string) bool {
    for _, p := range patterns {
        if strings.Contains(s, p) {
            return true
        }
    }
    return false
}
```

---

## Query Examples: Direct vs. AI Classification

| Query | Classification | Data Source | Response Time |
|-------|-----------------|-------------|----------------|
| "What's the error rate for payment-service?" | DIRECT (metric_query) | Prometheus | ~100ms |
| "CPU usage of inventory-service in the last hour?" | DIRECT (metric_query) | Prometheus | ~120ms |
| "How many replicas of payment-service?" | DIRECT (k8s_state) | K8s API | ~50ms |
| "What's the current deployment status?" | DIRECT (k8s_state) | K8s API | ~60ms |
| "Show me the last 5 deployments" | DIRECT (deployment_history) | SQLite | ~80ms |
| "When was the last rollback?" | DIRECT (deployment_history) | SQLite | ~70ms |
| "CPU headroom on worker-2?" | DIRECT (resource_headroom) | K8s + Prometheus | ~150ms |
| "Memory available on any worker?" | DIRECT (resource_headroom) | K8s + Prometheus | ~180ms |
| "What services call payment-service?" | DIRECT (dependency_static) | SQLite | ~60ms |
| **"I'm deploying payment-service v2.4.0. What should I worry about?"** | **AI (risk_analysis)** | **All 5 sources via MCP** | **~3s** |
| **"Will this deployment cascade-fail downstream?"** | **AI (impact_prediction)** | **All 5 sources via MCP** | **~2.5s** |
| **"Compare this deployment's risk with the last one"** | **AI (comparison)** | **All 5 sources via MCP** | **~3.5s** |
| **"Why did the last deployment rollback?"** | **AI (root_cause)** | **All 5 sources via MCP** | **~2s** |
| **"Should I deploy now or wait?"** | **AI (deployment_readiness)** | **All 5 sources via MCP** | **~3s** |

---

## Component Details: 5 MCP Tool Groups

### Tool Group 1: Cluster State Tools

**Purpose:** Expose real-time K8s cluster state via MCP.

**Backing Implementation:** Go backend queries K8s API, Python FastMCP wraps the response.

#### Tool: `get_deployment_status`

```
GET /api/v1/deployments/{service}

Function Signature (MCP):
{
  "name": "get_deployment_status",
  "description": "Get current deployment status for a service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {
        "type": "string",
        "description": "Service name (e.g., 'payment-service')"
      },
      "namespace": {
        "type": "string",
        "description": "K8s namespace (default: 'default')",
        "default": "default"
      }
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "namespace": "string",
  "replicas": {
    "desired": "int",
    "ready": "int",
    "updated": "int",
    "available": "int"
  },
  "image": "string",
  "status": "string", // "Running", "Pending", "Failed", "Unknown"
  "conditions": [
    {
      "type": "string", // "Available", "Progressing"
      "status": "string", // "True", "False"
      "reason": "string",
      "message": "string",
      "lastUpdateTime": "RFC3339"
    }
  ],
  "lastUpdate": "RFC3339"
}

Go Implementation (go/internal/k8s/client.go):
func (c *K8sClient) GetDeploymentStatus(ctx context.Context, service, namespace string) (*DeploymentStatus, error) {
    deployment, err := c.clientset.AppsV1().
        Deployments(namespace).
        Get(ctx, service, metav1.GetOptions{})
    if err != nil {
        return nil, err
    }
    
    status := &DeploymentStatus{
        Service:   service,
        Namespace: namespace,
        Replicas: ReplicaStatus{
            Desired:   int(*deployment.Spec.Replicas),
            Ready:     int(deployment.Status.ReadyReplicas),
            Updated:   int(deployment.Status.UpdatedReplicas),
            Available: int(deployment.Status.AvailableReplicas),
        },
        Image:      deployment.Spec.Template.Spec.Containers[0].Image,
        Status:     deriveStatus(deployment.Status.Conditions),
        LastUpdate: deployment.Status.ObservedGeneration,
    }
    // Convert conditions
    for _, cond := range deployment.Status.Conditions {
        status.Conditions = append(status.Conditions, Condition{
            Type:               cond.Type,
            Status:             string(cond.Status),
            Reason:             cond.Reason,
            Message:            cond.Message,
            LastUpdateTime:     cond.LastUpdateTime.Time,
        })
    }
    return status, nil
}
```

#### Tool: `get_resource_utilization`

```
GET /api/v1/pods/{service}/metrics

Function Signature (MCP):
{
  "name": "get_resource_utilization",
  "description": "Get current CPU/memory utilization for all pods of a service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {
        "type": "string",
        "description": "Service name"
      },
      "namespace": {
        "type": "string",
        "default": "default"
      }
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "pods": [
    {
      "name": "string",
      "node": "string",
      "cpu_usage_cores": "float",
      "cpu_request_cores": "float",
      "cpu_limit_cores": "float",
      "memory_usage_mb": "float",
      "memory_request_mb": "float",
      "memory_limit_mb": "float",
      "cpu_utilization_percent": "float", // usage / request * 100
      "memory_utilization_percent": "float"
    }
  ],
  "aggregate": {
    "total_cpu_usage_cores": "float",
    "total_cpu_requested_cores": "float",
    "total_memory_usage_mb": "float",
    "total_memory_requested_mb": "float",
    "avg_cpu_utilization_percent": "float",
    "avg_memory_utilization_percent": "float",
    "max_cpu_utilization_percent": "float",
    "max_memory_utilization_percent": "float"
  }
}

Go Implementation (go/internal/k8s/client.go):
func (c *K8sClient) GetResourceUtilization(ctx context.Context, service, namespace string) (*ResourceUtilization, error) {
    // 1. Get all pods for service
    pods, err := c.clientset.CoreV1().Pods(namespace).List(ctx, metav1.ListOptions{
        LabelSelector: fmt.Sprintf("app=%s", service),
    })
    if err != nil {
        return nil, err
    }
    
    // 2. For each pod, query Prometheus for current metrics
    util := &ResourceUtilization{Service: service}
    for _, pod := range pods.Items {
        metrics, err := c.promClient.QueryInstant(ctx, fmt.Sprintf(
            "container_cpu_usage_seconds_total{pod_name='%s'}", pod.Name,
        ))
        // Extract CPU, memory from pod spec + Prometheus metrics
        podUtil := &PodUtilization{
            Name:                    pod.Name,
            Node:                    pod.Spec.NodeName,
            CPUUsageCores:          parseMetric(metrics, "cpu"),
            CPURequestCores:        parseResourceRequest(pod, "cpu"),
            // ... similar for memory, limits
        }
        util.Pods = append(util.Pods, podUtil)
    }
    
    // 3. Calculate aggregates
    util.Aggregate = calculateAggregates(util.Pods)
    return util, nil
}
```

#### Tool: `get_node_headroom`

```
GET /api/v1/nodes/{node}/headroom

Function Signature (MCP):
{
  "name": "get_node_headroom",
  "description": "Get available CPU/memory/disk headroom on a node",
  "inputSchema": {
    "type": "object",
    "properties": {
      "node": {
        "type": "string",
        "description": "Node name (e.g., 'worker-1'). If omitted, returns headroom for all nodes."
      }
    }
  }
}

Response Schema:
{
  "nodes": [
    {
      "name": "string",
      "capacity": {
        "cpu_cores": "float",
        "memory_gb": "float",
        "disk_gb": "float"
      },
      "allocated": {
        "cpu_cores": "float",
        "memory_gb": "float"
      },
      "available": {
        "cpu_cores": "float",
        "memory_gb": "float",
        "disk_gb": "float" // from kubelet
      },
      "headroom_percent": {
        "cpu": "float", // available / capacity * 100
        "memory": "float",
        "disk": "float"
      },
      "status": "string", // "Ready", "NotReady", "Unknown"
      "pod_count": "int",
      "pod_limit": "int"
    }
  ]
}

Go Implementation (go/internal/k8s/client.go):
func (c *K8sClient) GetNodeHeadroom(ctx context.Context, nodeName string) (*NodeHeadroom, error) {
    var nodes []*v1.Node
    
    if nodeName != "" {
        node, err := c.clientset.CoreV1().Nodes().Get(ctx, nodeName, metav1.GetOptions{})
        if err != nil {
            return nil, err
        }
        nodes = []*v1.Node{node}
    } else {
        nodeList, err := c.clientset.CoreV1().Nodes().List(ctx, metav1.ListOptions{})
        if err != nil {
            return nil, err
        }
        for i := range nodeList.Items {
            nodes = append(nodes, &nodeList.Items[i])
        }
    }
    
    result := &NodeHeadroom{Nodes: make([]NodeHeadroomInfo, 0)}
    
    for _, node := range nodes {
        // Get node capacity
        capacity := NodeResources{
            CPUCores: parseQuantity(node.Status.Capacity[v1.ResourceCPU]),
            MemoryGB: parseQuantity(node.Status.Capacity[v1.ResourceMemory]) / 1024 / 1024 / 1024,
        }
        
        // Get allocated resources (sum of pod requests)
        pods, _ := c.clientset.CoreV1().Pods(v1.NamespaceAll).List(ctx, metav1.ListOptions{
            FieldSelector: "spec.nodeName=" + node.Name,
        })
        allocated := calculateAllocated(pods.Items)
        
        // Get available (from node status)
        available := NodeResources{
            CPUCores: parseQuantity(node.Status.Allocatable[v1.ResourceCPU]) - allocated.CPUCores,
            MemoryGB: (parseQuantity(node.Status.Allocatable[v1.ResourceMemory]) - 
                       allocated.MemoryGB*1024*1024*1024) / 1024 / 1024 / 1024,
        }
        
        info := NodeHeadroomInfo{
            Name:             node.Name,
            Capacity:         capacity,
            Allocated:        allocated,
            Available:        available,
            HeadroomPercent: HeadroomPercent{
                CPU:    available.CPUCores / capacity.CPUCores * 100,
                Memory: available.MemoryGB / capacity.MemoryGB * 100,
            },
            Status:   string(node.Status.Conditions[0].Type),
            PodCount: len(pods.Items),
        }
        result.Nodes = append(result.Nodes, info)
    }
    return result, nil
}
```

#### Tool: `get_hpa_status`

```
GET /api/v1/hpa/{service}

Function Signature (MCP):
{
  "name": "get_hpa_status",
  "description": "Get Horizontal Pod Autoscaler status for a service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "namespace": {"type": "string", "default": "default"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "hpa_exists": "bool",
  "current_replicas": "int",
  "desired_replicas": "int",
  "min_replicas": "int",
  "max_replicas": "int",
  "target_metric": "string", // "cpu_percent" or "custom_metric"
  "target_value": "string",
  "current_metric_value": "string",
  "scaling_events": [
    {
      "timestamp": "RFC3339",
      "from_replicas": "int",
      "to_replicas": "int",
      "reason": "string"
    }
  ]
}

Go Implementation (go/internal/k8s/client.go):
func (c *K8sClient) GetHPAStatus(ctx context.Context, service, namespace string) (*HPAStatus, error) {
    hpaList, err := c.clientset.AutoscalingV2().
        HorizontalPodAutoscalers(namespace).
        List(ctx, metav1.ListOptions{
            FieldSelector: fmt.Sprintf("metadata.name=%s", service),
        })
    if err != nil || len(hpaList.Items) == 0 {
        return &HPAStatus{Service: service, HPAExists: false}, nil
    }
    
    hpa := hpaList.Items[0]
    status := &HPAStatus{
        Service:         service,
        HPAExists:       true,
        CurrentReplicas: int(hpa.Status.CurrentReplicas),
        DesiredReplicas: int(hpa.Status.DesiredReplicas),
        MinReplicas:     int(*hpa.Spec.MinReplicas),
        MaxReplicas:     int(hpa.Spec.MaxReplicas),
    }
    
    // Extract target metric
    if len(hpa.Spec.Metrics) > 0 {
        metric := hpa.Spec.Metrics[0]
        if metric.Type == autoscalingv2.ResourceMetricSourceType {
            status.TargetMetric = string(metric.Resource.Name)
            status.TargetValue = metric.Resource.Target.AverageUtilization.String()
        }
    }
    
    // Get scaling events from events API
    events, _ := c.clientset.CoreV1().Events(namespace).List(ctx, metav1.ListOptions{
        InvolvedObject: &v1.ObjectReference{
            Kind: "HorizontalPodAutoscaler",
            Name: service,
        },
    })
    
    for _, ev := range events.Items {
        status.ScalingEvents = append(status.ScalingEvents, ScalingEvent{
            Timestamp: ev.LastTimestamp.Time,
            Reason:    ev.Reason,
            Message:   ev.Message,
        })
    }
    
    return status, nil
}
```

#### Tool: `get_recent_scaling_events`

```
GET /api/v1/scaling-events

Function Signature (MCP):
{
  "name": "get_recent_scaling_events",
  "description": "Get recent pod scaling events cluster-wide or for a specific service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {
        "type": "string",
        "description": "Optional: filter to a specific service"
      },
      "hours": {
        "type": "integer",
        "description": "Look back this many hours (default: 24)",
        "default": 24
      }
    }
  }
}

Response Schema:
{
  "events": [
    {
      "timestamp": "RFC3339",
      "service": "string",
      "from_replicas": "int",
      "to_replicas": "int",
      "trigger": "string", // "HPA", "manual", "rollout"
      "reason": "string"
    }
  ],
  "summary": {
    "total_scaling_events": "int",
    "services_scaled": ["string"],
    "avg_scale_up": "float",
    "avg_scale_down": "float"
  }
}

Go Implementation (go/internal/k8s/client.go):
func (c *K8sClient) GetRecentScalingEvents(ctx context.Context, service string, hours int) (*ScalingEventsResponse, error) {
    cutoff := time.Now().Add(-time.Duration(hours) * time.Hour)
    
    // Query K8s events
    events, err := c.clientset.CoreV1().Events(v1.NamespaceAll).List(ctx, metav1.ListOptions{})
    if err != nil {
        return nil, err
    }
    
    response := &ScalingEventsResponse{Events: make([]ScalingEvent, 0)}
    serviceScaledMap := make(map[string]bool)
    
    for _, ev := range events.Items {
        if ev.LastTimestamp.Time.After(cutoff) &&
           (ev.Reason == "ScaledUp" || ev.Reason == "ScaledDown") {
            
            if service == "" || extractServiceFromEvent(ev) == service {
                response.Events = append(response.Events, ScalingEvent{
                    Timestamp:   ev.LastTimestamp.Time,
                    Service:     extractServiceFromEvent(ev),
                    Trigger:     extractTrigger(ev),
                    Reason:      ev.Reason,
                })
                serviceScaledMap[extractServiceFromEvent(ev)] = true
            }
        }
    }
    
    // Calculate summary
    response.Summary.TotalScalingEvents = len(response.Events)
    for svc := range serviceScaledMap {
        response.Summary.ServicesScaled = append(response.Summary.ServicesScaled, svc)
    }
    
    return response, nil
}
```

---

### Tool Group 2: Metrics History Tools

**Purpose:** Query Prometheus for time-series metrics and historical patterns.

**Backing Implementation:** Go backend runs PromQL queries, Python FastMCP wraps results.

#### Tool: `query_service_load`

```
GET /api/v1/metrics/load/{service}

Function Signature (MCP):
{
  "name": "query_service_load",
  "description": "Query request rate/throughput for a service over a time range",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "duration": {"type": "string", "default": "24h", "description": "e.g., '24h', '7d', '30d'"},
      "step": {"type": "string", "default": "1m", "description": "Time bucket size"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "metric": "requests_per_second",
  "duration": "string",
  "time_series": [
    {
      "timestamp": "RFC3339",
      "value": "float"
    }
  ],
  "statistics": {
    "min": "float",
    "max": "float",
    "avg": "float",
    "p50": "float",
    "p95": "float",
    "p99": "float",
    "trend": "string" // "stable", "increasing", "decreasing"
  }
}

PromQL Query (go/internal/prometheus/queries.go):
// For 24 hours with 1-minute buckets
rate(http_requests_total{job="{service}"}[5m])

// With breakdown by status code
rate(http_requests_total{job="{service}"}[5m]) 
  by (status)

Go Implementation (go/internal/prometheus/client.go):
func (c *PrometheusClient) QueryServiceLoad(ctx context.Context, service, duration, step string) (*LoadTimeSeries, error) {
    query := fmt.Sprintf(
        "rate(http_requests_total{job='%s'}[5m])",
        service,
    )
    
    result, err := c.QueryRange(ctx, query, duration, step)
    if err != nil {
        return nil, err
    }
    
    ts := &LoadTimeSeries{
        Service:   service,
        Metric:    "requests_per_second",
        Duration:  duration,
        TimeSeries: make([]DataPoint, 0),
    }
    
    for _, point := range result.Data.Result[0].Values {
        ts.TimeSeries = append(ts.TimeSeries, DataPoint{
            Timestamp: time.Unix(int64(point[0].(float64)), 0),
            Value:    point[1].(float64),
        })
    }
    
    // Calculate statistics
    ts.Statistics = calculateStats(ts.TimeSeries)
    ts.Statistics.Trend = detectTrend(ts.TimeSeries)
    
    return ts, nil
}
```

#### Tool: `query_error_rate_history`

```
GET /api/v1/metrics/error-rate/{service}

Function Signature (MCP):
{
  "name": "query_error_rate_history",
  "description": "Query error rate for a service over time",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "duration": {"type": "string", "default": "24h"},
      "step": {"type": "string", "default": "5m"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "metric": "error_rate_percent",
  "duration": "string",
  "time_series": [
    {
      "timestamp": "RFC3339",
      "error_rate_percent": "float",
      "error_count": "int",
      "total_requests": "int",
      "status_breakdown": {
        "500": "int",
        "503": "int",
        "504": "int",
        "other": "int"
      }
    }
  ],
  "statistics": {
    "avg_error_rate_percent": "float",
    "max_error_rate_percent": "float",
    "min_error_rate_percent": "float",
    "p95_error_rate_percent": "float",
    "trend": "string"
  },
  "anomalies": [
    {
      "timestamp": "RFC3339",
      "error_rate_percent": "float",
      "deviation_sigma": "float",
      "reason": "string" // "spike", "degradation", etc.
    }
  ]
}

PromQL Query:
rate(http_requests_total{job="{service}",status=~"5.."}[5m]) / rate(http_requests_total{job="{service}"}[5m]) * 100

Go Implementation (go/internal/prometheus/client.go):
func (c *PrometheusClient) QueryErrorRateHistory(ctx context.Context, service, duration, step string) (*ErrorRateTimeSeries, error) {
    // Get error rate
    errorQuery := fmt.Sprintf(
        "rate(http_requests_total{job='%s',status=~'5..'}[5m]) / rate(http_requests_total{job='%s'}[5m]) * 100",
        service, service,
    )
    
    result, err := c.QueryRange(ctx, errorQuery, duration, step)
    if err != nil {
        return nil, err
    }
    
    ts := &ErrorRateTimeSeries{
        Service:    service,
        Metric:     "error_rate_percent",
        Duration:   duration,
        TimeSeries: make([]ErrorDataPoint, 0),
    }
    
    for _, point := range result.Data.Result[0].Values {
        errorRate := point[1].(float64)
        
        // Get error count by status code for this timestamp
        statusBreakdown, _ := c.getStatusCodeBreakdown(ctx, service, point[0].(float64))
        
        ts.TimeSeries = append(ts.TimeSeries, ErrorDataPoint{
            Timestamp:      time.Unix(int64(point[0].(float64)), 0),
            ErrorRatePercent: errorRate,
            StatusBreakdown: statusBreakdown,
        })
    }
    
    // Detect anomalies (simple: >3 sigma from mean)
    ts.Anomalies = detectAnomalies(ts.TimeSeries)
    
    return ts, nil
}
```

#### Tool: `query_dependency_traffic`

```
GET /api/v1/metrics/dependency-traffic

Function Signature (MCP):
{
  "name": "query_dependency_traffic",
  "description": "Query inter-service traffic patterns (who calls whom, request volume)",
  "inputSchema": {
    "type": "object",
    "properties": {
      "from_service": {
        "type": "string",
        "description": "Source service (optional). If omitted, returns all inter-service traffic."
      },
      "to_service": {
        "type": "string",
        "description": "Destination service (optional)"
      },
      "duration": {"type": "string", "default": "24h"},
      "include_latency": {"type": "boolean", "default": false}
    }
  }
}

Response Schema:
{
  "edges": [
    {
      "from_service": "string",
      "to_service": "string",
      "request_rate_per_sec": "float",
      "error_rate_percent": "float",
      "p99_latency_ms": "float",
      "volume_increase_factor": "float", // compare to baseline
      "status": "string" // "healthy", "stressed", "failing"
    }
  ],
  "graph": {
    "nodes": ["string"],
    "edges_count": "int"
  }
}

PromQL Queries:
// For inter-service requests (assuming Istio or similar)
sum by (source_service, destination_service) (rate(istio_requests_total[5m]))

// With error rate
sum by (source_service, destination_service, response_code) (rate(istio_requests_total[5m]))

Go Implementation (go/internal/prometheus/client.go):
func (c *PrometheusClient) QueryDependencyTraffic(ctx context.Context, fromService, toService, duration string, includeLatency bool) (*DependencyTraffic, error) {
    // Build query
    query := "sum by (source_service, destination_service) (rate(istio_requests_total[5m]))"
    
    if fromService != "" {
        query = fmt.Sprintf(
            "sum by (destination_service) (rate(istio_requests_total{source_service='%s'}[5m]))",
            fromService,
        )
    }
    
    result, err := c.QueryRange(ctx, query, duration, "5m")
    if err != nil {
        return nil, err
    }
    
    traffic := &DependencyTraffic{Edges: make([]Edge, 0)}
    
    for _, series := range result.Data.Result {
        labels := series.Metric
        edge := Edge{
            FromService: labels["source_service"].(string),
            ToService:   labels["destination_service"].(string),
            RequestRate: series.Value[1].(float64),
        }
        
        // Query error rate for this edge
        errQuery := fmt.Sprintf(
            "rate(istio_requests_total{source='%s',destination='%s',response_code=~'5..'}[5m]) / rate(istio_requests_total{source='%s',destination='%s'}[5m]) * 100",
            edge.FromService, edge.ToService, edge.FromService, edge.ToService,
        )
        errResult, _ := c.QueryInstant(ctx, errQuery)
        edge.ErrorRatePercent = parseMetricValue(errResult)
        
        // Optionally include latency
        if includeLatency {
            latQuery := fmt.Sprintf(
                "histogram_quantile(0.99, rate(istio_request_duration_milliseconds_bucket{source='%s',destination='%s'}[5m]))",
                edge.FromService, edge.ToService,
            )
            latResult, _ := c.QueryInstant(ctx, latQuery)
            edge.P99LatencyMs = parseMetricValue(latResult)
        }
        
        edge.Status = deriveEdgeStatus(edge)
        traffic.Edges = append(traffic.Edges, edge)
    }
    
    // Build graph summary
    traffic.Graph.NodesCount = len(deduplicateServices(traffic.Edges))
    traffic.Graph.EdgesCount = len(traffic.Edges)
    
    return traffic, nil
}
```

#### Tool: `compare_pre_post_deploy_metrics`

```
GET /api/v1/metrics/deployment-impact/{deployment-id}

Function Signature (MCP):
{
  "name": "compare_pre_post_deploy_metrics",
  "description": "Compare metrics before and after a deployment to assess impact",
  "inputSchema": {
    "type": "object",
    "properties": {
      "deployment_id": {
        "type": "string",
        "description": "ID of a past deployment from deployment history"
      },
      "metrics": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Which metrics to compare (default: all). e.g., ['cpu', 'error_rate', 'latency']"
      },
      "window_minutes": {
        "type": "integer",
        "description": "Minutes before/after to compare (default: 30)",
        "default": 30
      }
    },
    "required": ["deployment_id"]
  }
}

Response Schema:
{
  "deployment_id": "string",
  "service": "string",
  "deployment_timestamp": "RFC3339",
  "comparisons": {
    "service_metrics": {
      "cpu": {
        "before_avg": "float",
        "after_avg": "float",
        "change_percent": "float",
        "status": "string" // "increased", "decreased", "stable"
      },
      "error_rate": {
        "before_percent": "float",
        "after_percent": "float",
        "change_percent": "float"
      },
      "latency_p99_ms": {
        "before": "float",
        "after": "float",
        "change_percent": "float"
      }
    },
    "downstream_impact": [
      {
        "service": "string",
        "traffic_to_this_service_change_percent": "float",
        "error_rate_change_percent": "float",
        "impact_level": "string" // "none", "minor", "significant", "severe"
      }
    ]
  },
  "rollback_triggered": "bool",
  "rollback_reason": "string" // if applicable
}

Go Implementation (go/internal/prometheus/client.go):
func (c *PrometheusClient) ComparePrePostDeployMetrics(ctx context.Context, deploymentID string, metrics []string, windowMinutes int) (*DeploymentImpactComparison, error) {
    // Get deployment record
    deployment, err := c.db.GetDeployment(ctx, deploymentID)
    if err != nil {
        return nil, err
    }
    
    comparison := &DeploymentImpactComparison{
        DeploymentID:          deploymentID,
        Service:               deployment.Service,
        DeploymentTimestamp:   deployment.Timestamp,
        Comparisons:           make(map[string]MetricComparison),
        DownstreamImpact:      make([]DownstreamImpact, 0),
    }
    
    // Calculate windows
    preStart := deployment.Timestamp.Add(-time.Duration(windowMinutes) * time.Minute)
    preEnd := deployment.Timestamp
    postStart := deployment.Timestamp
    postEnd := deployment.Timestamp.Add(time.Duration(windowMinutes) * time.Minute)
    
    // For each metric, compare pre vs post
    for _, metric := range metrics {
        preResult := c.QueryRangeInstant(ctx, metric, preStart, preEnd)
        postResult := c.QueryRangeInstant(ctx, metric, postStart, postEnd)
        
        comparison.Comparisons[metric] = MetricComparison{
            BeforeAvg: calculateAverage(preResult),
            AfterAvg:  calculateAverage(postResult),
            ChangePercent: ((calculateAverage(postResult) - calculateAverage(preResult)) / calculateAverage(preResult)) * 100,
        }
    }
    
    // Check for rollback
    comparison.RollbackTriggered = deployment.RolledBack
    comparison.RollbackReason = deployment.RollbackReason
    
    return comparison, nil
}
```

---

### Tool Group 3: Deployment History Tools

**Purpose:** Track deployment events, outcomes, and patterns in SQLite.

**Backing Implementation:** SQLite queries expose deployment history and learned patterns.

#### SQLite Schema

```sql
-- Main deployment records table
CREATE TABLE deployments (
    id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    version TEXT NOT NULL,
    namespace TEXT DEFAULT 'default',
    deployed_at DATETIME NOT NULL,
    deployed_by TEXT,
    image TEXT,
    replicas_before INT,
    replicas_after INT,
    strategy TEXT, -- "rolling", "canary", "blue-green"
    status TEXT, -- "success", "partial", "rollback", "failed"
    rollback_triggered BOOLEAN DEFAULT FALSE,
    rollback_at DATETIME,
    rollback_reason TEXT,
    notes TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Pre-deployment snapshots
CREATE TABLE deployment_pre_snapshots (
    deployment_id TEXT PRIMARY KEY,
    cluster_cpu_headroom_percent REAL,
    cluster_memory_headroom_percent REAL,
    service_cpu_usage_cores REAL,
    service_memory_usage_mb REAL,
    service_error_rate_percent REAL,
    service_request_rate_per_sec REAL,
    dependent_service_health TEXT, -- JSON: {"payment-service": "healthy", ...}
    captured_at DATETIME NOT NULL,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

-- Post-deployment snapshots
CREATE TABLE deployment_post_snapshots (
    deployment_id TEXT PRIMARY KEY,
    captured_at DATETIME NOT NULL,
    snapshot_duration_minutes INT, -- e.g., 30 minutes after deploy
    service_cpu_usage_cores REAL,
    service_memory_usage_mb REAL,
    service_error_rate_percent REAL,
    service_request_rate_per_sec REAL,
    downstream_traffic_change_factor REAL, -- e.g., 2.8x
    downstream_errors BOOLEAN, -- did any downstream service error?
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

-- Rollback events
CREATE TABLE rollback_events (
    id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    service TEXT NOT NULL,
    triggered_at DATETIME NOT NULL,
    minutes_after_deploy INT,
    error_rate_at_trigger_percent REAL,
    error_rate_trend TEXT, -- "spike", "steady_high", "degradation"
    affected_endpoints TEXT, -- JSON: ["POST /checkout", "GET /orders"]
    root_cause_hypothesis TEXT,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

-- Learned patterns: e.g., "payment-service deployments cause X traffic spike to inventory-service"
CREATE TABLE deployment_patterns (
    id TEXT PRIMARY KEY,
    source_service TEXT NOT NULL,
    target_service TEXT,
    pattern_type TEXT, -- "traffic_multiplier", "error_correlation", "resource_surge"
    pattern_description TEXT,
    average_effect REAL, -- e.g., 2.8 for "2.8x traffic spike"
    occurrences INT, -- how many times observed
    last_observed DATETIME,
    confidence_percent REAL, -- 0-100
    created_at DATETIME,
    updated_at DATETIME
);

-- Indexes for fast queries
CREATE INDEX idx_deployments_service ON deployments(service);
CREATE INDEX idx_deployments_deployed_at ON deployments(deployed_at);
CREATE INDEX idx_deployment_patterns_source ON deployment_patterns(source_service);
CREATE INDEX idx_deployment_patterns_target ON deployment_patterns(target_service);
```

#### Tool: `get_deploy_history`

```
GET /api/v1/deployment-history/{service}

Function Signature (MCP):
{
  "name": "get_deploy_history",
  "description": "Get deployment history for a service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "limit": {"type": "integer", "default": 10},
      "days": {"type": "integer", "default": 30, "description": "Look back N days"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "deployments": [
    {
      "id": "string",
      "version": "string",
      "deployed_at": "RFC3339",
      "deployed_by": "string",
      "status": "string", // "success", "partial", "rollback", "failed"
      "replicas_before": "int",
      "replicas_after": "int",
      "rollback_triggered": "bool",
      "rollback_at": "RFC3339",
      "rollback_reason": "string"
    }
  ],
  "summary": {
    "total_deployments": "int",
    "successful_count": "int",
    "rollback_count": "int",
    "avg_days_between_deployments": "float",
    "rollback_rate_percent": "float"
  }
}

Go Implementation (go/internal/db/sqlite.go):
func (db *SQLiteClient) GetDeploymentHistory(ctx context.Context, service string, limit, days int) (*DeploymentHistory, error) {
    cutoff := time.Now().Add(-time.Duration(days) * 24 * time.Hour)
    
    query := `
    SELECT id, version, deployed_at, deployed_by, status, 
           replicas_before, replicas_after, rollback_triggered, 
           rollback_at, rollback_reason
    FROM deployments
    WHERE service = ? AND deployed_at > ?
    ORDER BY deployed_at DESC
    LIMIT ?
    `
    
    rows, err := db.conn.QueryContext(ctx, query, service, cutoff, limit)
    if err != nil {
        return nil, err
    }
    defer rows.Close()
    
    history := &DeploymentHistory{
        Service:      service,
        Deployments:  make([]Deployment, 0),
    }
    
    successCount := 0
    rollbackCount := 0
    
    for rows.Next() {
        var d Deployment
        if err := rows.Scan(&d.ID, &d.Version, &d.DeployedAt, &d.DeployedBy,
                           &d.Status, &d.ReplicasBefore, &d.ReplicasAfter,
                           &d.RollbackTriggered, &d.RollbackAt, &d.RollbackReason); err != nil {
            return nil, err
        }
        
        history.Deployments = append(history.Deployments, d)
        if d.Status == "success" {
            successCount++
        }
        if d.RollbackTriggered {
            rollbackCount++
        }
    }
    
    // Calculate summary
    history.Summary.TotalDeployments = len(history.Deployments)
    history.Summary.SuccessfulCount = successCount
    history.Summary.RollbackCount = rollbackCount
    history.Summary.RollbackRatePercent = float64(rollbackCount) / float64(history.Summary.TotalDeployments) * 100
    
    return history, nil
}
```

#### Tool: `get_rollback_events`

```
GET /api/v1/rollback-events/{service}

Function Signature (MCP):
{
  "name": "get_rollback_events",
  "description": "Get rollback events for a service",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "limit": {"type": "integer", "default": 10},
      "days": {"type": "integer", "default": 90}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "rollback_events": [
    {
      "id": "string",
      "deployment_id": "string",
      "deployment_version": "string",
      "triggered_at": "RFC3339",
      "minutes_after_deploy": "int",
      "error_rate_at_trigger_percent": "float",
      "error_rate_trend": "string",
      "affected_endpoints": ["string"],
      "root_cause_hypothesis": "string"
    }
  ],
  "patterns": {
    "most_common_rollback_reason": "string",
    "avg_minutes_to_rollback": "float",
    "rollback_within_first_15_minutes_count": "int"
  }
}

Go Implementation (go/internal/db/sqlite.go):
func (db *SQLiteClient) GetRollbackEvents(ctx context.Context, service string, limit, days int) (*RollbackEvents, error) {
    cutoff := time.Now().Add(-time.Duration(days) * 24 * time.Hour)
    
    query := `
    SELECT r.id, r.deployment_id, d.version, r.triggered_at, 
           r.minutes_after_deploy, r.error_rate_at_trigger_percent,
           r.error_rate_trend, r.affected_endpoints, r.root_cause_hypothesis
    FROM rollback_events r
    JOIN deployments d ON r.deployment_id = d.id
    WHERE d.service = ? AND r.triggered_at > ?
    ORDER BY r.triggered_at DESC
    LIMIT ?
    `
    
    rows, err := db.conn.QueryContext(ctx, query, service, cutoff, limit)
    if err != nil {
        return nil, err
    }
    defer rows.Close()
    
    result := &RollbackEvents{
        Service:        service,
        RollbackEvents: make([]RollbackEvent, 0),
    }
    
    var minutesSum int
    earlyRollbackCount := 0
    
    for rows.Next() {
        var re RollbackEvent
        var affectedStr string
        if err := rows.Scan(&re.ID, &re.DeploymentID, &re.DeploymentVersion,
                           &re.TriggeredAt, &re.MinutesAfterDeploy,
                           &re.ErrorRateAtTriggerPercent, &re.ErrorRateTrend,
                           &affectedStr, &re.RootCauseHypothesis); err != nil {
            return nil, err
        }
        
        json.Unmarshal([]byte(affectedStr), &re.AffectedEndpoints)
        result.RollbackEvents = append(result.RollbackEvents, re)
        
        minutesSum += re.MinutesAfterDeploy
        if re.MinutesAfterDeploy <= 15 {
            earlyRollbackCount++
        }
    }
    
    if len(result.RollbackEvents) > 0 {
        result.Patterns.AvgMinutesToRollback = float64(minutesSum) / float64(len(result.RollbackEvents))
        result.Patterns.EarlyRollbackCount = earlyRollbackCount
        result.Patterns.MostCommonReason = findMostCommonReason(result.RollbackEvents)
    }
    
    return result, nil
}
```

#### Tool: `get_deploy_impact_pattern`

```
GET /api/v1/deploy-impact-patterns/{service}

Function Signature (MCP):
{
  "name": "get_deploy_impact_pattern",
  "description": "Get learned patterns about how deployments of a service impact downstream services",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "min_confidence_percent": {"type": "integer", "default": 70}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "patterns": [
    {
      "pattern_type": "string", // "traffic_multiplier", "error_correlation"
      "target_service": "string",
      "pattern_description": "string",
      "average_effect": "float", // e.g., 2.8 for traffic multiplier
      "occurrences": "int",
      "confidence_percent": "float",
      "examples": [
        {
          "deployment_id": "string",
          "observed_effect": "float",
          "date": "RFC3339"
        }
      ]
    }
  ],
  "risk_summary": "string"
}

Go Implementation (go/internal/db/sqlite.go):
func (db *SQLiteClient) GetDeployImpactPattern(ctx context.Context, service string, minConfidence int) (*DeployImpactPatterns, error) {
    query := `
    SELECT id, target_service, pattern_type, pattern_description, 
           average_effect, occurrences, confidence_percent, last_observed
    FROM deployment_patterns
    WHERE source_service = ? AND confidence_percent >= ?
    ORDER BY confidence_percent DESC
    `
    
    rows, err := db.conn.QueryContext(ctx, query, service, minConfidence)
    if err != nil {
        return nil, err
    }
    defer rows.Close()
    
    patterns := &DeployImpactPatterns{
        Service:  service,
        Patterns: make([]Pattern, 0),
    }
    
    for rows.Next() {
        var p Pattern
        if err := rows.Scan(&p.PatternType, &p.TargetService, &p.PatternDescription,
                           &p.AverageEffect, &p.Occurrences, &p.ConfidencePercent,
                           &p.LastObserved); err != nil {
            return nil, err
        }
        patterns.Patterns = append(patterns.Patterns, p)
    }
    
    // Generate risk summary
    patterns.RiskSummary = generateRiskSummary(patterns.Patterns)
    
    return patterns, nil
}
```

---

### Tool Group 4: Dependency Mapper Tools

**Purpose:** Build and query the service dependency graph.

**Backing Implementation:** Infer from Prometheus inter-service metrics, store in SQLite cache.

#### Tool: `map_service_dependencies`

```
GET /api/v1/dependencies/{service}

Function Signature (MCP):
{
  "name": "map_service_dependencies",
  "description": "Get the dependency graph: which services does this service call, and who calls it",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "depth": {"type": "integer", "default": 2, "description": "How many levels of dependencies to include"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "calls": [
    {
      "service": "string",
      "criticality": "string", // "critical", "important", "optional"
      "failure_mode": "string", // "cascade_failure", "degraded", "none"
      "health": "string" // "healthy", "stressed", "failing"
    }
  ],
  "called_by": [
    {
      "service": "string",
      "criticality": "string",
      "health": "string"
    }
  ],
  "graph": {
    "depth": "int",
    "all_services": ["string"],
    "critical_path": ["string"]
  }
}

Go Implementation (go/internal/k8s/dependency_mapper.go):
func (dm *DependencyMapper) MapServiceDependencies(ctx context.Context, service string, depth int) (*ServiceDependencyGraph, error) {
    graph := &ServiceDependencyGraph{
        Service:   service,
        Calls:     make([]DependencyEdge, 0),
        CalledBy:  make([]DependencyEdge, 0),
        Graph:     GraphSummary{Depth: depth},
    }
    
    // Option 1: Query Prometheus inter-service traffic
    // (assumes Istio or similar metric instrumentation)
    outgoing, err := dm.queryOutgoingDependencies(ctx, service)
    if err == nil {
        graph.Calls = outgoing
    } else {
        // Option 2: Fall back to static dependency file (YAML, ConfigMap, etc.)
        graph.Calls = dm.getStaticDependencies(service)
    }
    
    // Query incoming dependencies
    incoming, _ := dm.queryIncomingDependencies(ctx, service)
    graph.CalledBy = incoming
    
    // Determine criticality and failure modes for each
    for i := range graph.Calls {
        graph.Calls[i].Criticality = determineCriticality(graph.Calls[i].Service)
        graph.Calls[i].FailureMode = determineFailureMode(service, graph.Calls[i].Service)
    }
    
    // Get current health of dependencies
    for i := range graph.Calls {
        health, _ := dm.getServiceHealth(ctx, graph.Calls[i].Service)
        graph.Calls[i].Health = health
    }
    
    // Build graph summary
    allServices := deduplicateServices(append(graph.Calls, graph.CalledBy...))
    graph.Graph.AllServices = allServices
    graph.Graph.CriticalPath = determineCriticalPath(graph)
    
    return graph, nil
}

func (dm *DependencyMapper) queryOutgoingDependencies(ctx context.Context, service string) ([]DependencyEdge, error) {
    // Query Prometheus for all destinations this service calls
    query := fmt.Sprintf(
        "sum by (destination_service) (rate(istio_requests_total{source_service='%s'}[5m]))",
        service,
    )
    
    result, err := dm.promClient.QueryInstant(ctx, query)
    if err != nil {
        return nil, err
    }
    
    edges := make([]DependencyEdge, 0)
    for _, series := range result.Data.Result {
        edges = append(edges, DependencyEdge{
            Service: series.Metric["destination_service"].(string),
            TrafficRatePerSec: series.Value[1].(float64),
        })
    }
    
    return edges, nil
}

func (dm *DependencyMapper) getStaticDependencies(service string) []DependencyEdge {
    // Fallback: read from ConfigMap or config file
    // Returns hardcoded dependencies if Prometheus unavailable
    staticDeps := map[string][]string{
        "payment-service": {"inventory-service", "fraud-detection-service", "notification-service"},
        "checkout-service": {"payment-service", "inventory-service"},
        "inventory-service": {"analytics-service"},
        // ...
    }
    
    edges := make([]DependencyEdge, 0)
    for _, dep := range staticDeps[service] {
        edges = append(edges, DependencyEdge{Service: dep})
    }
    return edges
}
```

#### Tool: `check_dependency_health`

```
GET /api/v1/dependencies/{service}/health

Function Signature (MCP):
{
  "name": "check_dependency_health",
  "description": "Get current health status of all services a given service depends on",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"}
    },
    "required": ["service"]
  }
}

Response Schema:
{
  "service": "string",
  "dependencies": [
    {
      "service": "string",
      "status": "string", // "healthy", "degraded", "unhealthy", "unavailable"
      "indicators": {
        "error_rate_percent": "float",
        "p99_latency_ms": "float",
        "availability_percent": "float",
        "rate_limit_utilization_percent": "float"
      },
      "risk": "string", // "none", "low", "medium", "high"
      "recommended_action": "string"
    }
  ],
  "overall_dependency_health": "string" // "healthy", "caution", "unhealthy"
}

Go Implementation (go/internal/k8s/dependency_mapper.go):
func (dm *DependencyMapper) CheckDependencyHealth(ctx context.Context, service string) (*DependencyHealthReport, error) {
    // Get dependencies
    deps, err := dm.MapServiceDependencies(ctx, service, 1)
    if err != nil {
        return nil, err
    }
    
    report := &DependencyHealthReport{
        Service:      service,
        Dependencies: make([]DependencyHealth, 0),
    }
    
    for _, dep := range deps.Calls {
        health := &DependencyHealth{
            Service: dep.Service,
            Indicators: HealthIndicators{
                ErrorRatePercent:           getErrorRate(ctx, dep.Service),
                P99LatencyMs:              getLatency(ctx, dep.Service),
                AvailabilityPercent:       getAvailability(ctx, dep.Service),
                RateLimitUtilizationPercent: getRateLimitUtilization(ctx, dep.Service),
            },
        }
        
        // Determine overall health based on indicators
        health.Status = deriveHealthStatus(health.Indicators)
        health.Risk = deriveRisk(health.Status, dep.Criticality)
        health.RecommendedAction = recommendedAction(health.Risk, dep.Service)
        
        report.Dependencies = append(report.Dependencies, *health)
    }
    
    // Calculate overall health
    report.OverallDependencyHealth = calculateOverallHealth(report.Dependencies)
    
    return report, nil
}
```

---

### Tool Group 5: Risk Analyzer Tool

**Purpose:** Aggregate data from all other tool groups and produce structured risk briefs.

**Backing Implementation:** Python FastMCP calls Go backend for all data, Claude reasons across results.

#### Tool: `generate_risk_brief`

```
POST /api/v1/analyze/risk-brief

Function Signature (MCP):
{
  "name": "generate_risk_brief",
  "description": "Generate a comprehensive pre-deployment risk analysis",
  "inputSchema": {
    "type": "object",
    "properties": {
      "service": {"type": "string"},
      "version": {"type": "string"},
      "deployment_context": {
        "type": "string",
        "description": "Optional context about the deployment (e.g., 'performance improvement', 'bug fix')"
      }
    },
    "required": ["service", "version"]
  }
}

Response Schema (JSON):
{
  "service": "string",
  "version": "string",
  "analysis_timestamp": "RFC3339",
  "resource_feasibility": {
    "status": "string", // "feasible", "constrained", "not_feasible"
    "headroom": {
      "cpu_percent": "float",
      "memory_percent": "float",
      "disk_percent": "float"
    },
    "bottleneck": "string", // if constrained/not_feasible
    "recommendation": "string"
  },
  "dependency_health": {
    "status": "string", // "healthy", "caution", "stressed", "unhealthy"
    "stressed_services": [
      {
        "service": "string",
        "current_metric": "string",
        "current_value": "float",
        "threshold": "float",
        "headroom_percent": "float"
      }
    ],
    "recommendation": "string"
  },
  "historical_comparison": {
    "last_deployment": {
      "version": "string",
      "date": "RFC3339",
      "status": "string",
      "rollback_triggered": "bool"
    },
    "pattern_analysis": {
      "typical_impact_on_downstream": [
        {
          "service": "string",
          "traffic_increase_factor": "float",
          "confidence_percent": "float"
        }
      ],
      "success_rate_percent": "float",
      "rollback_rate_percent": "float"
    },
    "comparison_summary": "string"
  },
  "warnings": [
    "string" // e.g., "downstream inventory-service at 92% rate limit"
  ],
  "overall_risk_level": "string", // "safe", "caution", "high-risk", "do-not-deploy"
  "recommendations": [
    "string" // actionable steps before/after deploy
  ],
  "confidence_percent": "float" // how confident is this analysis?
}

Go Backend Implementation (go/internal/router/ai.go):
func (r *Router) GenerateRiskBrief(ctx context.Context, service, version string) (*RiskBrief, error) {
    brief := &RiskBrief{
        Service:              service,
        Version:             version,
        AnalysisTimestamp:   time.Now(),
    }
    
    // Collect all data in parallel
    clusterStateChan := make(chan *ClusterState)
    deployHistoryChan := make(chan *DeploymentHistory)
    depHealthChan := make(chan *DependencyHealthReport)
    metricsHistoryChan := make(chan *MetricsHistory)
    
    go func() {
        state, _ := r.k8sClient.GetResourceUtilization(ctx, service, "default")
        clusterStateChan <- state
    }()
    
    go func() {
        hist, _ := r.dbClient.GetDeploymentHistory(ctx, service, 10, 30)
        deployHistoryChan <- hist
    }()
    
    go func() {
        health, _ := r.depMapper.CheckDependencyHealth(ctx, service)
        depHealthChan <- health
    }()
    
    go func() {
        metrics, _ := r.promClient.QueryServiceLoad(ctx, service, "24h", "1h")
        metricsHistoryChan <- metrics
    }()
    
    // Wait for all to complete
    clusterState := <-clusterStateChan
    deployHistory := <-deployHistoryChan
    depHealth := <-depHealthChan
    metricsHistory := <-metricsHistoryChan
    
    // Now pass to MCP for AI reasoning
    briefFromAI, err := r.mcp.InvokeTool(ctx, "generate_risk_brief", map[string]interface{}{
        "cluster_state": clusterState,
        "deploy_history": deployHistory,
        "dependency_health": depHealth,
        "metrics_history": metricsHistory,
    })
    if err != nil {
        return nil, err
    }
    
    // Parse and return
    json.Unmarshal(briefFromAI.Output, brief)
    return brief, nil
}

Python MCP Implementation (python/mcp_server/tools/risk_analyzer.py):
@mcp_server.tool()
async def generate_risk_brief(
    service: str,
    version: str,
    cluster_state: dict,
    deploy_history: dict,
    dependency_health: dict,
    metrics_history: dict
) -> dict:
    """
    Synthesize all data sources into a structured risk assessment.
    This is where Claude's reasoning comes in—no single query can do this.
    """
    
    # Build context for Claude
    context = f"""
    Pre-deployment risk analysis for {service} v{version}
    
    CLUSTER STATE:
    {json.dumps(cluster_state, indent=2)}
    
    DEPLOYMENT HISTORY:
    {json.dumps(deploy_history, indent=2)}
    
    DEPENDENCY HEALTH:
    {json.dumps(dependency_health, indent=2)}
    
    METRICS HISTORY:
    {json.dumps(metrics_history, indent=2)}
    """
    
    # Invoke Claude via MCP
    prompt = f"""
    You are a deployment safety expert. Analyze the above data and provide a structured risk assessment.
    
    Focus on:
    1. Resource feasibility - do we have headroom?
    2. Dependency health - are downstream services already stressed?
    3. Historical patterns - what happened last time?
    4. Specific warnings - what could go wrong?
    
    Respond with JSON matching this schema:
    {{
      "resource_feasibility": {{"status": "feasible|constrained|not_feasible", ...}},
      "dependency_health": {{"status": "healthy|caution|stressed", ...}},
      "warnings": ["string"],
      "overall_risk_level": "safe|caution|high-risk|do-not-deploy",
      "recommendations": ["string"]
    }}
    """
    
    # This invokes Claude's reasoning
    response = await mcp_server.get_claude_response(context, prompt)
    return json.loads(response)
```

---

## Data Flow Diagrams

### Safe Deployment Analysis Flow

```
User Query: "I'm deploying payment-service v2.4.0. What's the risk?"
    ↓
Go Router: Classify as AI → risk_analysis
    ↓
Parallel Data Collection (via MCP tool calls):
    ├─→ get_deployment_status(payment-service)
    │   └─ K8s API: "5 replicas ready"
    │
    ├─→ get_resource_utilization(payment-service)
    │   └─ Prometheus: "CPU avg 25%, memory 30%"
    │
    ├─→ get_node_headroom()
    │   └─ K8s API: "40% CPU headroom cluster-wide"
    │
    ├─→ get_deploy_history(payment-service)
    │   └─ SQLite: "10 past deployments, 1 rollback"
    │
    ├─→ map_service_dependencies(payment-service)
    │   └─ Prometheus: "calls inventory-service, fraud-detection"
    │
    ├─→ check_dependency_health(payment-service)
    │   └─ Prometheus: "inventory-service at 92% rate limit (!)"
    │
    └─→ query_service_load(payment-service, 7d)
        └─ Prometheus: "normal pattern, no anomalies"
    
    ↓
Claude Reasoning (via MCP):
    "Deployment feasible. 40% CPU headroom. ✓
     BUT downstream inventory-service is at 92% rate limit. ⚠️
     Last 3 payment-service deployments caused 2.8x traffic spike to inventory-service.
     Pattern match → HIGH RISK of inventory-service failure.
     RECOMMENDATION: Scale inventory-service first."
    
    ↓
Response: Risk Brief JSON
    {
      "resource_feasibility": "feasible",
      "dependency_health": "stressed",
      "warnings": [
        "Downstream inventory-service is at 92% rate limit",
        "Historical pattern: payment-service deployments cause 2.8x traffic spike"
      ],
      "overall_risk_level": "caution",
      "recommendations": [
        "Scale inventory-service to 8 replicas before deploying",
        "Monitor inventory-service rate limit utilization for 30 minutes post-deploy"
      ]
    }
```

### Risky Deployment Analysis Flow

```
User Query: "I'm deploying fraud-detection v1.8.0. Analyze."
    ↓
Data Collection:
    ├─→ get_deployment_status(fraud-detection)
    │   └─ "2 replicas, 1 crash-looping"
    │
    ├─→ get_resource_utilization(fraud-detection)
    │   └─ "High CPU variance, memory leak suspected"
    │
    ├─→ get_node_headroom()
    │   └─ "Only 8% CPU headroom on one node"
    │
    ├─→ get_deploy_history(fraud-detection)
    │   └─ "Last deployment rolled back after 8 minutes. Error rate spiked to 12%"
    │
    └─→ check_dependency_health(fraud-detection)
        └─ "Payment-service depends on fraud-detection for every transaction"
    
    ↓
Claude Reasoning:
    "DO NOT DEPLOY. Multiple red flags:
     1. Current replica is crash-looping (pod restarts)
     2. Insufficient headroom (8% is critical minimum)
     3. Last deployment caused 12% error spike within 8 minutes
     4. Payment-service depends on this service for every transaction
     
     If fraud-detection fails → payment pipeline down → revenue impact
     
     ACTION: Investigate crash-loop. Fix root cause. Increase cluster resources. Deploy to staging first."
    
    ↓
Response:
    {
      "overall_risk_level": "do-not-deploy",
      "warnings": [
        "Current deployment is crash-looping",
        "Only 8% CPU headroom remaining",
        "Last deployment rolled back with 12% error spike",
        "Payment-service down if fraud-detection fails"
      ],
      "recommendations": [
        "DO NOT DEPLOY",
        "Investigate crash-loop root cause first",
        "Increase cluster capacity before attempting deployment"
      ]
    }
```

### Wrong Analysis Case (Known Failure Pattern)

```
User Query: "Deploy inventory-service v3.2.0?"
    ↓
Data Collection:
    ├─→ get_deploy_history(inventory-service)
    │   └─ "Last 2 versions (3.1.0, 3.0.9) both caused issues"
    │
    ├─→ get_rollback_events(inventory-service)
    │   └─ "Rolled back 3.1.0 after 12 minutes. Memory leak under load."
    │
    ├─→ get_deploy_impact_pattern(inventory-service)
    │   └─ "Pattern: inventory deployments → 2x latency spike → checkout failures"
    │
    └─→ query_error_rate_history(inventory-service, 30d)
        └─ "Degradation trend over past month"
    
    ↓
Claude Reasoning:
    "CAUTION TO HIGH RISK.
     This service has a pattern of issues:
     - Last 2 versions both problematic
     - v3.1.0 memory leak caused rollback
     - Each deploy causes 2x latency spike affecting checkout
     
     Risk: Another rollback within 15 minutes
     Pattern confidence: 85% (based on 3 similar deployments)
     
     HOWEVER: Code review shows v3.2.0 fixes the memory leak. Different scenario.
     Lower risk IF memory leak actually fixed.
     
     RECOMMENDATION: Load test v3.2.0 in staging. Verify memory stability. Deploy to canary 10% first."
    
    ↓
Response:
    {
      "overall_risk_level": "caution",
      "historical_comparison": {
        "success_rate_percent": 20, // only 20% of recent deploys succeeded
        "rollback_rate_percent": 40,
        "comparison_summary": "Last 2 versions failed. This version should be different if memory leak fixed, but verify first."
      },
      "warnings": [
        "Last 2 versions caused issues",
        "Pattern: inventory deployments cause 2x latency spike affecting checkout",
        "Service shows degradation trend over past month"
      ],
      "recommendations": [
        "Load test v3.2.0 in staging first",
        "Verify memory leak fix",
        "Deploy to canary (10% of traffic) before full rollout"
      ]
    }
```

---

## Full Directory Structure

```
mcp-deploy-intel/
├── README.md
├── PROPOSAL.md
├── ARCHITECTURE.md (this file)
├── Makefile
├── go.mod
├── go.sum
├── .gitignore
│
├── go/
│   ├── go.mod
│   ├── go.sum
│   ├── cmd/
│   │   └── backend/
│   │       └── main.go
│   │
│   └── internal/
│       ├── models/
│       │   ├── request.go          # Request/response types
│       │   ├── riskbrief.go        # Risk brief structures
│       │   ├── cluster.go          # K8s-related types
│       │   ├── metrics.go          # Prometheus types
│       │   ├── deployment.go       # Deployment types
│       │   └── dependency.go       # Dependency types
│       │
│       ├── k8s/
│       │   ├── client.go           # K8s API wrapper
│       │   ├── models.go           # K8s data models
│       │   └── dependency_mapper.go
│       │
│       ├── prometheus/
│       │   ├── client.go           # Prometheus query wrapper
│       │   ├── queries.go          # PromQL templates
│       │   └── parser.go           # Response parsing
│       │
│       ├── db/
│       │   ├── sqlite.go           # SQLite wrapper
│       │   ├── schema.go           # Table definitions
│       │   ├── queries.go          # SQL queries
│       │   └── migrations.go       # Schema migrations
│       │
│       ├── router/
│       │   ├── classifier.go       # Query classification
│       │   ├── direct.go           # Direct-path handlers
│       │   ├── ai.go               # AI-path handlers
│       │   └── middleware.go       # Auth, logging
│       │
│       └── config/
│           └── config.go           # Config parsing
│
├── python/
│   ├── requirements.txt
│   ├── setup.py
│   ├── Makefile
│   │
│   ├── mcp_server/
│   │   ├── __init__.py
│   │   ├── main.py                # FastMCP entry point
│   │   │
│   │   ├── tools/
│   │   │   ├── __init__.py
│   │   │   ├── cluster_state.py    # 5 tools
│   │   │   ├── metrics_history.py  # 4 tools
│   │   │   ├── deployment_history.py # 3 tools
│   │   │   ├── dependency_mapper.py # 2 tools
│   │   │   └── risk_analyzer.py    # 1 tool
│   │   │
│   │   ├── clients/
│   │   │   ├── __init__.py
│   │   │   ├── backend.py          # HTTP client to Go backend
│   │   │   └── models.py           # Shared data models
│   │   │
│   │   └── utils/
│   │       ├── __init__.py
│   │       ├── promql_builder.py
│   │       ├── logging.py
│   │       └── error_handler.py
│
├── k8s/
│   ├── kind-cluster.yaml           # kind cluster config
│   ├── namespaces.yaml             # namespaces
│   │
│   ├── services/
│   │   ├── payment-service/
│   │   │   ├── deployment.yaml
│   │   │   ├── service.yaml
│   │   │   └── configmap.yaml
│   │   ├── inventory-service/
│   │   │   └── ...
│   │   ├── fraud-detection-service/
│   │   │   └── ...
│   │   ├── notification-service/
│   │   │   └── ...
│   │   ├── checkout-service/
│   │   │   └── ...
│   │   └── analytics-service/
│   │       └── ...
│   │
│   ├── prometheus.yaml
│   ├── prometheus-service.yaml
│   │
│   ├── metrics-loader/
│   │   ├── deployment.yaml         # Job to load synthetic metrics
│   │   └── scripts/
│   │       └── load_metrics.py
│   │
│   └── rbac.yaml
│
├── data/
│   ├── .gitignore                  # Don't commit DB
│   ├── deployments.db              # SQLite (created at runtime)
│   │
│   ├── synthetic_metrics.json      # 7-day synthetic metrics
│   ├── deployment_records.json     # 10 past deployments
│   └── service_graph.json          # Static dependency graph
│
├── docker/
│   ├── Dockerfile.backend
│   ├── Dockerfile.mcp
│   └── compose.yaml
│
├── tests/
│   ├── integration/
│   │   ├── test_direct_paths.go
│   │   ├── test_ai_paths.py
│   │   ├── test_hybrid_router_test.go
│   │   └── test_end_to_end.go
│   │
│   ├── fixtures/
│   │   ├── sample_cluster_state.json
│   │   ├── sample_deployment_history.json
│   │   ├── sample_metrics.json
│   │   ├── sample_dependency_graph.json
│   │   └── sample_risk_briefs.json
│   │
│   └── mocks/
│       ├── mock_k8s_client.go
│       ├── mock_prometheus_client.go
│       └── mock_sqlite_client.go
│
├── docs/
│   ├── API.md                      # HTTP API reference
│   ├── DEPLOYMENT.md               # Production deployment guide
│   ├── TROUBLESHOOTING.md
│   ├── EXAMPLES.md                 # Real-world usage examples
│   └── EXTENDING.md                # How to add new tools/features
│
└── scripts/
    ├── install_kind.sh             # Install kind cluster
    ├── load_metrics.sh             # Populate Prometheus
    ├── load_deployments.sh         # Populate SQLite
    └── generate_test_data.py       # Generate synthetic data
```

---

## SQLite Deployment History Schema

```sql
-- Core tables

CREATE TABLE deployments (
    id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    version TEXT NOT NULL,
    namespace TEXT DEFAULT 'default',
    deployed_at DATETIME NOT NULL,
    deployed_by TEXT,
    image TEXT,
    replicas_before INTEGER,
    replicas_after INTEGER,
    strategy TEXT DEFAULT 'rolling',
    status TEXT NOT NULL, -- success, partial, rollback, failed
    rollback_triggered BOOLEAN DEFAULT FALSE,
    rollback_at DATETIME,
    rollback_reason TEXT,
    notes TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE deployment_pre_snapshots (
    deployment_id TEXT PRIMARY KEY,
    cluster_cpu_headroom_percent REAL,
    cluster_memory_headroom_percent REAL,
    service_cpu_usage_cores REAL,
    service_memory_usage_mb REAL,
    service_error_rate_percent REAL,
    service_request_rate_per_sec REAL,
    dependent_service_health TEXT, -- JSON
    captured_at DATETIME NOT NULL,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

CREATE TABLE deployment_post_snapshots (
    deployment_id TEXT PRIMARY KEY,
    snapshot_duration_minutes INTEGER,
    captured_at DATETIME NOT NULL,
    service_cpu_usage_cores REAL,
    service_memory_usage_mb REAL,
    service_error_rate_percent REAL,
    service_request_rate_per_sec REAL,
    downstream_traffic_change_factor REAL,
    downstream_errors BOOLEAN,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

CREATE TABLE rollback_events (
    id TEXT PRIMARY KEY,
    deployment_id TEXT NOT NULL,
    service TEXT NOT NULL,
    triggered_at DATETIME NOT NULL,
    minutes_after_deploy INTEGER,
    error_rate_at_trigger_percent REAL,
    error_rate_trend TEXT,
    affected_endpoints TEXT, -- JSON
    root_cause_hypothesis TEXT,
    FOREIGN KEY (deployment_id) REFERENCES deployments(id)
);

CREATE TABLE deployment_patterns (
    id TEXT PRIMARY KEY,
    source_service TEXT NOT NULL,
    target_service TEXT,
    pattern_type TEXT,
    pattern_description TEXT,
    average_effect REAL,
    occurrences INTEGER,
    last_observed DATETIME,
    confidence_percent REAL,
    created_at DATETIME,
    updated_at DATETIME
);

-- Indexes
CREATE INDEX idx_deployments_service ON deployments(service);
CREATE INDEX idx_deployments_timestamp ON deployments(deployed_at);
CREATE INDEX idx_rollback_service ON rollback_events(service);
CREATE INDEX idx_patterns_source ON deployment_patterns(source_service);
CREATE INDEX idx_patterns_target ON deployment_patterns(target_service);

-- Initialization script
INSERT INTO deployments VALUES
    ('deploy-001', 'payment-service', '2.3.0', 'default', 
     datetime('2026-04-13 10:30:00'), 'alice', 'payment:2.3.0',
     5, 5, 'rolling', 'success', FALSE, NULL, NULL, NULL, CURRENT_TIMESTAMP),
    ...
```

---

## Demo Environment Setup

### 6 Interconnected Microservices

1. **payment-service** (3 replicas)
   - Processes payments
   - Calls: inventory-service, fraud-detection, notification-service
   - Typical load: 500 req/sec
   - Rate limit: 1000 req/sec per replica

2. **inventory-service** (4 replicas, initially)
   - Manages stock
   - Called by: payment-service, checkout-service
   - Typical load: 800 req/sec
   - **TEST CASE: Starts at 92% rate limit (920 req/sec)**

3. **fraud-detection-service** (2 replicas)
   - Validates transactions
   - Called by: payment-service
   - Typical load: 300 req/sec
   - Failure mode: If unavailable, payment-service fails

4. **notification-service** (3 replicas)
   - Sends emails/SMS
   - Called by: payment-service
   - Typical load: 200 req/sec
   - Failure mode: Optional (graceful degradation)

5. **checkout-service** (2 replicas)
   - Shopping cart checkout
   - Calls: payment-service, inventory-service
   - Typical load: 400 req/sec

6. **analytics-service** (1 replica)
   - Logs events
   - Called by: all services
   - Typical load: 2000 req/sec (high fanout)
   - Failure mode: Optional (errors don't block checkout)

### 7-Day Synthetic Prometheus History

Pre-loaded data includes:
- **3 hours ago:** Normal operation
- **2 hours ago:** Payment-service traffic increased to 1200 req/sec (due to marketing campaign)
- **1 hour ago:** Inventory-service hit rate limit, dropped requests
- **45 minutes ago:** Fraud-detection service had 2% error spike
- **30 minutes ago:** Returned to normal
- **Now:** Stable state

### 10 Past Deployments (for pattern learning)

1. **payment-service v2.2.0** (7 days ago): Success. Caused 2.5x inventory traffic spike, recovered in 45 min.
2. **payment-service v2.2.1** (6 days ago): Success. Caused 2.9x inventory traffic spike.
3. **inventory-service v2.1.0** (5 days ago): Rollback after 8 minutes. Memory leak.
4. **fraud-detection v1.7.0** (4 days ago): Success. Caused 1.2x error rate spike.
5. **checkout-service v1.4.0** (3 days ago): Success.
6. **notification-service v3.0.0** (2 days ago): Partial failure (1/3 replicas failed).
7. **payment-service v2.3.0** (1 day ago): Success. Caused 2.8x inventory traffic.
8. **inventory-service v2.2.0** (12 hours ago): Success.
9. **analytics-service v4.1.0** (6 hours ago): Success.
10. **fraud-detection v1.7.1** (2 hours ago): Success. Caused 0.5% error rate increase.

### Learned Patterns (in deployment_patterns table)

- payment-service deployments → 2.8x inventory-service traffic (confidence: 85%, 3 occurrences)
- inventory-service deployments → 10-50 minute stabilization window (confidence: 80%, 2 occurrences)
- fraud-detection deployments → 0.5% error rate spike (confidence: 70%, 2 occurrences)

---

## Complete Data Flows

### Flow 1: Safe Deployment Analysis

```
INPUT: service=payment-service, version=2.4.0

1. Router classifies as AI → risk_analysis

2. Parallel data collection (all MCP tools called at once):
   └─ concurrent HTTP calls to Go backend for:
      ├─ get_deployment_status(payment-service) → 5 replicas ready
      ├─ get_resource_utilization(payment-service) → CPU 25%, memory 30%
      ├─ get_node_headroom() → 40% CPU available cluster-wide
      ├─ get_deploy_history(payment-service) → 10 past deployments
      ├─ map_service_dependencies(payment-service) → calls inventory, fraud-detection
      ├─ check_dependency_health(payment-service) → inventory at 92% (!), fraud-detect healthy
      └─ query_service_load(payment-service, 7d) → stable pattern

3. Claude receives all data and reasons:
   Input to Claude: All 7 data responses as JSON context
   Prompt: "Analyze pre-deployment risk for payment-service v2.4.0"
   
   Claude's reasoning:
   - "Service itself healthy: 5 replicas ready, CPU/memory utilization normal"
   - "Cluster has 40% headroom → deployment feasible"
   - "BUT: Downstream inventory-service is at 92% rate limit"
   - "Pattern match: Last 3 payment deployments caused 2.8x traffic spike to inventory"
   - "If pattern holds: inventory will exceed rate limit in 15-20 minutes"
   - "Recommendation: Scale inventory-service first"

4. Output: Risk brief JSON
   {
     "resource_feasibility": "feasible",
     "dependency_health": "stressed",
     "warnings": [
       "inventory-service at 92% rate limit",
       "Historical pattern: 2.8x traffic spike expected"
     ],
     "overall_risk_level": "caution",
     "recommendations": [
       "Scale inventory-service to 8 replicas",
       "Monitor 30 min post-deploy"
     ]
   }
```

### Flow 2: Risky Deployment Analysis

```
INPUT: service=fraud-detection-service, version=1.8.0

1. Router classifies as AI → risk_analysis

2. Parallel data collection:
   ├─ get_deployment_status() → 2 replicas, 1 crash-looping
   ├─ get_resource_utilization() → High variance, memory suspect
   ├─ get_node_headroom() → 8% CPU available (critical!)
   ├─ get_deploy_history() → Last deployment rolled back in 8 minutes
   ├─ map_service_dependencies() → payment-service depends on this 100%
   └─ check_dependency_health() → payment-service would fail if unavailable

3. Claude's reasoning:
   - "Current deployment unstable: 1 crash-looping replica"
   - "Cluster in critical state: only 8% headroom"
   - "Red flag: Last deployment caused 12% error spike within 8 minutes"
   - "Business impact: This is critical path for all payments"
   - "Recommendation: DO NOT DEPLOY"

4. Output: Risk brief
   {
     "overall_risk_level": "do-not-deploy",
     "warnings": [
       "Current deployment is crash-looping",
       "Only 8% CPU headroom (critical)",
       "Last deployment rolled back with errors",
       "Payment-service would be unavailable if this fails"
     ],
     "recommendations": [
       "DO NOT DEPLOY",
       "Investigate crash-loop first",
       "Increase cluster capacity"
     ]
   }
```

### Flow 3: Wrong Analysis Case (Known Failure Pattern)

```
INPUT: service=inventory-service, version=3.2.0

1. Router classifies as AI → risk_analysis

2. Parallel data collection:
   ├─ get_deploy_history(inventory-service)
   │   └─ Last 2 versions (3.1.0, 3.0.9) both caused issues
   ├─ get_rollback_events(inventory-service)
   │   └─ v3.1.0 rolled back after 12 minutes. Memory leak.
   ├─ get_deploy_impact_pattern(inventory-service)
   │   └─ Pattern: inventory deployments → 2x latency spike
   └─ query_error_rate_history(inventory-service, 30d)
       └─ Degradation trend observed

3. Claude's reasoning:
   - "Pattern match: Last 2 versions failed"
   - "Specific failure: v3.1.0 had memory leak → rollback"
   - "BUT: Release notes for v3.2.0 claim memory leak fixed"
   - "Question: Is the fix real? Different from previous?"
   - "Verdict: Medium risk. The fix might work, but history suggests caution."
   - "Recommendation: Staging test + canary deploy"

4. Output: Risk brief
   {
     "overall_risk_level": "caution",
     "historical_comparison": {
       "last_deployments": [
         {"version": "3.1.0", "status": "rollback", "reason": "memory leak"},
         {"version": "3.0.9", "status": "issues"}
       ],
       "pattern": "Recent versions unstable"
     },
     "warnings": [
       "Last 2 versions caused issues",
       "Pattern: inventory deployments cause 2x latency spike"
     ],
     "recommendations": [
       "Load test v3.2.0 in staging",
       "Verify memory leak fix",
       "Deploy to canary (10%) first"
     ]
   }
```

---

## Build Timeline: 3-4 Weeks

### Week 1: Foundation

**Days 1-2: Go Backend Core**
- K8s API client wrapper (get_deployment_status, get_resource_utilization)
- Prometheus client wrapper (query_service_load, query_error_rate_history)
- Query classifier logic
- HTTP router with `/query` and `/analyze` endpoints

**Days 3-4: Data Layer**
- SQLite schema + client wrapper
- Deployment history queries
- Pattern detection queries

**Days 5: Testing**
- Unit tests for classifier
- Integration tests for K8s/Prometheus clients (mocked)

### Week 2: MCP + Advanced Tools

**Days 6-7: Python MCP Foundation**
- FastMCP setup
- HTTP client to Go backend
- Tool schemas and signatures

**Days 8-10: MCP Tool Groups**
- Cluster State tools (5 tools)
- Metrics History tools (4 tools)
- Deployment History tools (3 tools)
- Dependency Mapper tools (2 tools)
- Risk Analyzer tool (1 tool, the synthesis piece)

**Days 11: Integration**
- End-to-end test: query → Go router → MCP tools → Claude reasoning → risk brief

### Week 3: Demo + Refinement

**Days 12-13: Demo Environment**
- kind cluster setup
- 6 interconnected microservices
- Synthetic Prometheus history loader
- Deployment records seeder

**Days 14-15: Testing**
- Full integration tests on demo cluster
- Verify all query paths (direct + AI)
- Load test latency benchmarks

### Week 4: Polish

**Days 16-17: Documentation**
- ARCHITECTURE.md (this file)
- API reference
- Troubleshooting guide

**Days 18-19: Real-world Examples**
- Case studies based on demo deployments
- Before/after comparisons
- Failure prevention walkthroughs

**Days 20: Final Testing + Demo**
- Live demo rehearsal
- Edge case testing
- Performance benchmarks
- Ready for presentation

---

## Deployment Model

### Development

```
make cluster-up        # Start kind cluster
make build-backend     # Build Go binary
make build-mcp         # Build Python MCP server
make run-backend       # Start Go backend (watches K8s)
make run-mcp           # Start MCP server (stdio)
make load-demo-data    # Seed Prometheus + SQLite
```

### Production (future)

- Go backend runs in-cluster as Deployment (2-3 replicas)
- Python MCP server runs as sidecar or separate pod
- SQLite upgraded to PostgreSQL
- Prometheus remote storage (S3, GCS, or managed service)
- K8s Service Accounts for RBAC
- Ingress for HTTP access to backend
- OIDC/OAuth for authentication

---

## Dependency Versions (Pinned)

### Go

```
go 1.22

require (
    k8s.io/client-go v0.31.0
    k8s.io/api v0.31.0
    github.com/prometheus/client_golang v1.20.0
    github.com/mattn/go-sqlite3 v1.14.22
    github.com/gorilla/mux v1.8.1
)
```

### Python

```
python = "^3.11"

fastmcp = "0.2.0"
anthropic = "0.20.0"
pydantic = "^2.6"
requests = "^2.31.0"
```

---

## Query Classification Examples

1. **"Error rate for payment-service last hour?"** → DIRECT (metric_query)
2. **"Replicas of inventory-service?"** → DIRECT (k8s_state)
3. **"Last 5 deployments?"** → DIRECT (deployment_history)
4. **"CPU headroom on worker-2?"** → DIRECT (resource_headroom)
5. **"Who calls fraud-detection?"** → DIRECT (dependency_static)
6. **"Deploy payment-service v2.4. Risks?"** → AI (risk_analysis)
7. **"Compare this to the last payment-service deployment"** → AI (comparison)
8. **"Will deploying this cascade-fail?"** → AI (impact_prediction)
9. **"Why did the last deployment rollback?"** → AI (root_cause)
10. **"Should I deploy now or wait?"** → AI (deployment_readiness)

---

End of ARCHITECTURE.md
