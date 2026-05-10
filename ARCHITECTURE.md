# System Architecture Reference

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    CLIENT APPLICATION                        │
│                (REST API / Web Client)                       │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      │ HTTP + SSE Streaming
                      ↓
        ┌─────────────────────────────────┐
        │    FastAPI Application (8000)   │
        ├─────────────────────────────────┤
        │ 5 Endpoints                     │
        │ • /query         → Orchestrate  │
        │ • /stream        → Real-time    │
        │ • /traces        → Audit trail  │
        │ • /evals/latest  → Results      │
        │ • /prompts       → Approval     │
        └────────────┬────────────────────┘
                     │
        ┌────────────┴──────────────────┐
        │                               │
        ↓                               ↓
    ┌─────────────┐           ┌───────────────┐
    │Orchestrator │           │Background     │
    │Agent        │           │Worker         │
    └──────┬──────┘           └───────┬───────┘
           │                          │
    ┌──────┴──────┬─────────────┬─────┴──────┐
    ↓             ↓             ↓            ↓
┌────────┐  ┌────────────┐  ┌──────────┐  ┌─────────┐
│Decomp  │  │Retrieval   │  │Critique  │  │Synthesis│
│Agent   │  │Agent       │  │Agent     │  │Agent    │
└────┬───┘  └────┬───────┘  └────┬─────┘  └────┬────┘
     │           │               │             │
     └───────────┴───────────────┴─────────────┘
                 │
                 ↓ (All via SharedContext)
        ┌────────────────────┐
        │  Tool Execution    │
        ├────────────────────┤
        │ 1. Web Search      │
        │ 2. Code Execution  │
        │ 3. Data Lookup     │
        │ 4. Self-Reflection │
        └────────┬───────────┘
                 │
        ┌────────┴──────────────┐
        ↓                       ↓
    ┌─────────────┐      ┌────────────────┐
    │Context      │      │Structured      │
    │Manager      │      │Logger          │
    │(Budget)     │      │(Audit Trail)   │
    └────────┬────┘      └─────────┬──────┘
             │                     │
             └─────────┬───────────┘
                       ↓
            ┌──────────────────────┐
            │  PostgreSQL Database │
            ├──────────────────────┤
            │ • ExecutionJobs      │
            │ • ToolCallLogs       │
            │ • EvaluationRuns     │
            │ • PromptVersions     │
            │ • PromptRewrites     │
            │ • PolicyViolations   │
            └──────────────────────┘
```

## Execution Flow: Single Query to Final Answer

```
User Query
    ↓
[1] OrchestratorAgent receives query
    │
    ├─→ Check execution plan (routing decisions logged)
    │
    ├─[PHASE 1: DECOMPOSITION]
    │   DecompositionAgent.execute()
    │   ├→ Parse query
    │   ├→ Create subtasks with dependencies
    │   ├→ Add to SharedContext
    │   └→ Log: AGENT_START, AGENT_END
    │
    ├─[PHASE 2: RETRIEVAL]
    │   RetrievalAgent.execute()
    │   ├→ Call WebSearchTool (hop 1)
    │   ├→ Log: TOOL_CALL, TOOL_RESULT
    │   ├→ Call DataLookupTool (hop 2)
    │   ├→ Log: TOOL_CALL, TOOL_RESULT
    │   ├→ Multi-hop reasoning
    │   ├→ Create claims with source chunks
    │   └→ Store retrieved_chunks in context
    │
    ├─[PHASE 3: CRITIQUE]
    │   CritiqueAgent.execute()
    │   ├→ Review all agent outputs
    │   ├→ Assign confidence scores to claims
    │   ├→ Flag disagreements (specific spans)
    │   ├→ Detect contradictions
    │   └→ Log: CONTRADICTION event
    │
    ├─[PHASE 4: SYNTHESIS]
    │   SynthesisAgent.execute()
    │   ├→ Merge all outputs
    │   ├→ Resolve contradictions
    │   ├→ Create provenance map
    │   │   (sentence → [(agent, chunk_id)])
    │   └→ Set final answer in context
    │
    ├→ ContextManager enforces budget
    │   └→ If violated: raise ContextBudgetViolation
    │
    └→ StructuredLogger captures all events
        ├→ Queryable by agent/time/type
        ├→ Input/output hashes
        └→ Policy violations
        
Final Answer + Provenance Map + Audit Trail
```

## Tool Call Flow with Retry Logic

```
Agent calls tool:
    ↓
Tool.execute(input_data)
    ├→ Validate input
    │   ├─ Success → Continue
    │   └─ Failure → Return error_code="malformed_input"
    │
    ├→ Execute operation
    │   ├─ Success → Return data
    │   ├─ Timeout → Return error_code="timeout"
    │   ├─ Empty results → Return error_code="empty_results"
    │   └─ Other error → Return error_code="execution_error"
    │
    └→ Log: latency_ms, retry_count, was_accepted
    
If result not accepted:
    ├→ Log: TOOL_RESULT with was_accepted=false
    ├→ Agent evaluates if retry worth trying
    ├→ If retries left AND error is recoverable:
    │   ├→ Modify input
    │   └→ Retry (increment retry_count)
    └─ Else:
        └─ Proceed with None result or fallback
```

## Evaluation Flow

```
EvaluationHarness.run_evaluation():
    │
    ├─[For each of 15 test cases]:
    │   ├→ Create SharedContext with test query
    │   ├→ Run through Orchestrator
    │   ├→ Score across 6 dimensions:
    │   │   ├─ Correctness
    │   │   ├─ CitationAccuracy  
    │   │   ├─ ContradictionResolution
    │   │   ├─ ToolEfficiency
    │   │   ├─ BudgetCompliance
    │   │   └─ CritiqueAgreement
    │   │
    │   └─ Each dimension:
    │       ├→ Score: 0.0 to 1.0
    │       ├→ Justification: Detailed explanation
    │       └→ Metadata: Supporting data
    │
    ├─ Store results in database
    │
    └─ Return:
        ├─ Per-test scores
        ├─ Summary statistics
        ├─ Breakdown by category
        └─ Breakdown by dimension
```

## Self-Improving Loop

```
Evaluation Results
    ↓
MetaAgent.analyze_eval_failures()
    ├→ Group failures by dimension
    ├→ Find worst-performing dimension
    └→ Identify failure patterns
    
    ↓
MetaAgent.propose_prompt_rewrite()
    ├→ Analyze failure patterns
    ├→ Propose targeted improvements
    ├→ Generate structured diff
    ├→ Estimate expected improvement %
    └→ Store with status="pending"
    
    ↓
Human Review (via API)
    ├→ POST /api/v1/prompts/approve
    │   ├─ Approved → status="approved"
    │   └─ Rejected → status="rejected"
    
    ↓ [If Approved]
BackgroundWorker.apply_prompt_rewrite()
    ├→ Update prompt in database
    ├→ Re-evaluate on previously failed cases
    ├→ Calculate actual improvement %
    ├→ Log decision with metadata
    └→ Store results for future reference
    
Result: Performance delta tracked, fully auditable
```

## Context Budget Lifecycle

```
Start Job
    ↓
For each Agent:
    ├→ Register: register_agent(agent_id, max_tokens)
    │   └─ Creates AgentBudget record
    │
    ├→ Pre-check: check_budget_available(agent_id, tokens)
    │   ├─ Sufficient? → True ✓
    │   └─ Insufficient? → False, agent must handle
    │
    ├→ Add context: add_context(agent_id, text)
    │   ├→ Count tokens using tiktoken
    │   ├→ Check: used + new > max?
    │   │   ├─ No → Consume tokens, return
    │   │   └─ Yes → Raise ContextBudgetViolation
    │   │
    │   └→ If violation:
    │       ├─ Log policy violation
    │       ├─ Exception propagates
    │       └─ Orchestrator handles error
    │
    └→ Budget report: get_budget_report()
        └─ {agent_id → {max, used, remaining, pct}}

If overflow imminent:
    ├→ Call compress_context(text)
    │   ├─ Preserve structured data (citations, JSON, scores)
    │   ├─ Lossy compress conversational text
    │   └─ Return compressed with [COMPRESSED] marker
    │
    └→ Continue with compressed context
```

## Logging Architecture

```
Every Agent Action
    ├→ log_agent_start()
    │   ├─ timestamp
    │   ├─ agent_id
    │   ├─ event_type="agent_start"
    │   ├─ input_hash
    │   └─ metadata
    │
    ├→ [During execution]
    │   ├─ log_tool_call()
    │   ├─ log_tool_result()
    │   └─ log_contradiction()
    │
    └→ log_agent_end()
        ├─ timestamp
        ├─ agent_id
        ├─ event_type="agent_end"
        ├─ output_hash
        ├─ latency_ms
        ├─ token_count
        ├─ policy_violations[]
        └─ metadata

Result: Execution Trace
    ├─ Query events by agent/type/time
    ├─ Reconstruct full execution sequence
    ├─ Hash verification for integrity
    ├─ Diff detection for regressions
    └─ Policy violation reports
```

## Database Schema

```
ExecutionJobs
├─ job_id PK
├─ user_query
├─ final_answer
├─ status
├─ execution_context (JSON)
├─ created_at
└─ 1:N ToolCallLogs
   └─ 1:N PromptUsage

ToolCallLogs
├─ call_id PK
├─ job_id FK
├─ agent_id
├─ tool_name
├─ input_data (JSON)
├─ output_data (JSON)
├─ error
├─ latency_ms
├─ retry_count
└─ was_accepted

EvaluationRuns
├─ eval_id PK
├─ created_at
├─ test_set_version
├─ prompt_versions (JSON)
├─ results (JSON)
└─ summary (JSON)

TestCases
├─ case_id PK
├─ category
├─ query
├─ expected_answer
└─ metadata

EvaluationScores
├─ score_id PK
├─ eval_id FK
├─ case_id FK
├─ answer_correctness
├─ citation_accuracy
├─ contradiction_resolution
├─ tool_efficiency
├─ budget_compliance
├─ critique_agreement
├─ average_score
└─ (justifications for each dimension)

PromptVersions
├─ version_id PK
├─ agent_id
├─ prompt_text
├─ version_number
├─ approved
├─ approval_date
└─ metadata

PromptRewrites
├─ rewrite_id PK
├─ eval_id FK
├─ agent_id
├─ original_version_id FK
├─ original_prompt
├─ proposed_prompt
├─ improvement_reasoning
├─ expected_improvement %
├─ diff (JSON)
├─ status
├─ decision_date
├─ actual_improvement %
└─ reeval_results (JSON)

ExecutionTraces
├─ trace_id PK
├─ job_id FK
├─ events (JSON)
├─ decisions (JSON)
└─ contradictions (JSON)

PolicyViolations
├─ violation_id PK
├─ job_id FK
├─ agent_id
├─ violation_type
├─ details (JSON)
└─ created_at
```

## Streaming Architecture (Server-Sent Events)

```
Client subscribes: GET /api/v1/stream/{job_id}
    │
    └─→ OpenConnection(SSE)
        │
        ├─→ Server starts polling for events
        │   └─ Every 100ms
        │
        ├─→ New events arrive
        │   ├─ AGENT_START
        │   │   data: {agent_id, phase, event_type}
        │   │
        │   ├─ TOOL_CALL
        │   │   data: {tool_name, latency_ms, retry_count}
        │   │
        │   ├─ ROUTING_DECISION
        │   │   data: {decision, justification, selected_agents}
        │   │
        │   └─ AGENT_END
        │       data: {agent_id, output_hash, latency_ms}
        │
        └──→ Client receives real-time stream
            ├─ Updates UI with agent status
            ├─ Shows tool calls in flight
            ├─ Displays budget remaining
            └─ Monitors for completion
```

---

This architecture enables:
✓ Transparent agent coordination
✓ Explicit failure handling
✓ Complete auditability
✓ Easy debugging and monitoring
✓ Reproducible evaluation
✓ Self-improvement loop
✓ Production-grade reliability
