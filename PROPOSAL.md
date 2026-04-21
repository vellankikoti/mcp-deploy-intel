# Conference Proposal: mcp-deploy-intel

---

## CFP Title

**Before You Deploy: MCP-Powered Impact Analysis That Tells You What Will Break**

---

## Track

**Track:** DevOps / Platform Engineering / Architecture

**Session Length:** 25 minutes + 5 minutes Q&A

**Format:** Technical deep-dive with live demo

---

## Abstract

**The Problem**

Deployment day is still a guessing game. Engineers check *one* data source before rolling out:
- "Do we have resource headroom?" (K8s API)
- "Is the service history clean?" (deployment logs)
- "Are metrics spiking?" (Prometheus dashboard)

Nobody checks *all five simultaneously*—because it requires integrating data from completely different systems and holding complex patterns in working memory. The result: deployments that look safe in isolation trigger cascading failures downstream.

Real example: A payment-service upgrade looks perfect in isolation. Cluster has 40% CPU headroom. Service itself is healthy. Metrics are green. But downstream inventory-service is already at 92% rate limit. The last three payment-service deployments each caused a 2.8x traffic surge to inventory-service. This time, inventory-service hits its rate limit 15 minutes post-deploy and drops 8% of requests. The outage might have been prevented by pre-deployment analysis, but nobody had the complete picture.

**The Solution**

**mcp-deploy-intel** is a hybrid reasoning engine that closes the feedback loop. It's powered by the Model Context Protocol—but here's the key insight: **not every query needs Claude**. The system intelligently routes:

- **Direct path** (no AI): "What's the current replica count?" → Go backend queries K8s API in ~50ms
- **Direct path** (no AI): "What's the error rate?" → Go backend queries Prometheus in ~150ms
- **AI path** (reasoning): "I'm deploying payment-service v2.4.0. What should I worry about?" → FastMCP calls 5 tool groups in parallel, Claude synthesizes cluster state + metrics history + deployment patterns + dependency graphs into a structured risk brief in ~3 seconds

The system doesn't just answer questions—it teaches. Every deployment is recorded. Pre-deploy snapshots, post-deploy metrics, outcomes. The system learns: "Last 3 payment-service deployments spiked inventory-service traffic by 2.8x." This becomes a prediction rule.

**What You'll See**

This talk walks through the complete architecture and includes a live demo of the hybrid engine in action:

1. **The classifier**: How the Go backend decides whether a query needs AI reasoning or can be answered directly
2. **The data layer**: How a single SQLite table + K8s API + Prometheus becomes the source of truth for all deployment decisions
3. **The MCP layer**: 5 tool groups (cluster state, metrics history, deployment history, dependency mapping, risk analysis) that expose logical data to Claude
4. **Live demo**: 
   - Direct query: "Current load on inventory-service?" (instant response)
   - AI query: "I'm deploying payment-service. What's the risk?" (complete synthesis)
   - Dependency impact: "Will this cascade-fail downstream?" (with historical comparison)
5. **The killer example**: Why the system would have predicted the inventory-service failure before it happened

**Why This Matters**

MCP is powerful for single-source queries. But real-world deployment decisions are *multi-source problems*. This talk shows how to architect a production-grade MCP system that:
- Uses AI for reasoning, not data collection
- Keeps latency low (direct queries ~200ms, AI queries ~3s)
- Learns from every deployment
- Gives teams the complete picture before they click deploy

This pattern applies beyond deployments: any operational decision that requires synthesizing data from multiple sources (incident response, capacity planning, cost optimization) can use the same hybrid engine architecture.

---

## Target Conferences

1. **MCP Dev Summit 2026** (primary target)
   - Audience: MCP tool builders, platform engineers, systems architects
   - Timing: Q2-Q3 2026
   - Why: Core technical audience that understands MCP patterns and deployment workflows

2. **KubeCon North America 2026** (secondary)
   - Audience: Kubernetes operators, DevOps engineers, SREs
   - Why: mcp-deploy-intel is a solved K8s deployment problem; appeals to practitioners

3. **Velocity / O'Reilly DevOps Conferences 2026**
   - Audience: Platform teams, infrastructure leaders
   - Why: Pre-deployment impact analysis is a critical workflow problem

4. **LeadDev / OpenDev 2026**
   - Audience: Engineering leaders, platform team leads
   - Why: Decision-making framework for deployment risk

---

## Why This Will Be Selected

**1. Solves a Real Problem**
Nobody checks all five data sources before deploying. This system does. If your conference talks to people who've had deployment-caused outages, they'll recognize the problem immediately.

**2. MCP as a Reasoning Layer (Not Just a Data Layer)**
Most MCP talks focus on "expose your data as tools." This talk demonstrates MCP as a *reasoning platform*—using Claude to synthesize multi-source data into actionable insights. It's a deeper architectural pattern.

**3. Hybrid Engine Is Novel**
The classifier that routes queries (direct vs. AI path) is not obvious. Most systems invoke AI for everything or nothing. This talk shows how to make that routing decision intelligently.

**4. Clear Demo Value**
The system is visually understandable in a 25-minute slot:
- A simple pre-deployment risk query with visible data sources
- A dependency graph showing the cascade failure risk
- Before/after comparison (what would have happened without the analysis)
- The system correctly predicting an outage that *actually happened* in the cluster

**5. Applicable Across Industries**
The hybrid reasoning pattern applies to:
- Incident response (synthesize logs + metrics + runbooks)
- Capacity planning (combine utilization + growth trends + cost)
- Cost optimization (analyze workload patterns + pricing + alternatives)
- Security incident response (correlate alerts + logs + vulnerability data)

Attendees will see this as a template for their own multi-source reasoning problems.

**6. Strong Technical Depth**
The talk doesn't skim the surface. It includes:
- Query classification pseudocode
- SQLite schema for deployment history
- MCP tool signatures and data flow
- Real PromQL queries
- Actual failure case studies

Platform teams will walk away with concrete patterns they can implement.

**7. Honest About Failure Cases**
The talk acknowledges where the system *doesn't* work:
- AI path can't predict novel failure modes
- Synthetic metrics in dev don't match production patterns
- Dependency graphs inferred from inter-service traffic can be incomplete
- False positives can cause unnecessary caution

This credibility makes the successes more convincing.

---

## Session Outline (25 minutes)

**0-2 min: Hook**
- "A payment-service deployment looked perfect. We had CPU headroom. Metrics were green. But 15 minutes later, inventory-service hit its rate limit and dropped 8% of requests. This outage was predictable. Here's how."

**2-6 min: The Problem**
- Engineers check one data source before deploying
- The five data sources (K8s, Prometheus, deployment history, dependency graph, resource utilization)
- Why humans can't integrate them in real time

**6-10 min: The Solution Architecture**
- Hybrid engine philosophy (direct vs. AI path)
- Go backend as single source of truth
- MCP tool groups as reasoning interface
- Query classifier pseudocode

**10-14 min: Live Demo**
- Direct query: "What's the current load?" (~50ms)
- AI query: "Should I deploy payment-service v2.4.0?" (~3s)
- System predicts inventory-service will be stressed
- Show historical comparison proving the prediction

**14-20 min: Deep Technical Dive**
- SQLite schema for deployment history (3 minutes)
- MCP tool signatures: cluster_state, metrics_history, deployment_history, dependency_mapper, risk_analyzer (4 minutes)
- Data flow for a complete analysis (2 minutes)

**20-23 min: Why This Matters Beyond Deployments**
- The hybrid engine pattern applies to incident response, capacity planning, cost optimization
- When to use direct path vs. AI path
- Cost and latency implications

**23-25 min: Closing + Q&A setup**
- Summary: "Not every question needs Claude. Not every question should skip Claude. The classifier is the secret."

---

## Why Now?

- **MCP maturity**: Claude's MCP support is now stable. Systems thinking is moving from "how do I expose data?" to "how do I expose reasoning?"
- **Deployment automation adoption**: More teams are automating deployment decisions. Pre-deployment analysis is becoming table stakes.
- **LLM reasoning capabilities**: Claude now handles multi-source synthesis reliably. The pattern is viable.
- **Platform engineering trend**: Teams are building internal platforms. mcp-deploy-intel is a reference architecture for platform teams.

---

## Materials Provided

- Slide deck (keynote/pdf)
- Live demo environment (Docker Compose, 5-minute setup)
- Code repository (public GitHub, MIT license)
- Sample deployment analyses (3-5 real-world case studies)
- Attendee handout (single-page guide to implementing the hybrid engine pattern)

---

## Speaker Notes

This talk assumes:
- Audience has deployed to production systems
- Audience understands K8s, Prometheus, deployment workflows
- Audience is familiar with Claude or has used LLMs before
- No requirement to have used MCP previously

The demo will be pre-loaded and tested. If live coding is needed, there will be a fallback video.

---

## Success Metrics

A successful talk will result in:
- Attendees understanding when to invoke AI vs. when to skip it
- Platform teams writing down the hybrid routing pattern for their own systems
- At least one attendee asking "How do we apply this to incident response?"
- Strong scores on "I learned something I can apply to my work" and "This was technically deep"

---

## Bio (for speaker slot)

[Name] is a platform engineer at [company] who has debugged deployments at 3am too many times. This talk comes from the conviction that deployments should be boring—informed by complete data, predicted before they fail, and automated with confidence.

