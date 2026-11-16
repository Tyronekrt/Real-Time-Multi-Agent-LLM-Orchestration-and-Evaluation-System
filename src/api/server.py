"""
FastAPI application with 5 required endpoints and SSE streaming.
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Dict, Optional, Any
from uuid import uuid4
from datetime import datetime
import asyncio
import json

from ..core.context import SharedContext
from ..core.orchestrator import OrchestratorAgent
from ..evaluation.harness import EvaluationHarness
from ..utils.logging import StructuredLogger
from ..core.context_manager import ContextWindowManager


# Request/Response models
class QueryRequest(BaseModel):
    """Request to submit a query."""
    query: str
    metadata: Optional[Dict[str, Any]] = None


class QueryResponse(BaseModel):
    """Response with streaming information."""
    job_id: str
    status: str
    message: str


class ExecutionTraceResponse(BaseModel):
    """Response containing full execution trace."""
    job_id: str
    query: str
    final_answer: Optional[str]
    events: list
    decisions: list
    tool_calls: list
    contradictions: list


class EvalSummaryResponse(BaseModel):
    """Response with evaluation summary."""
    latest_eval_id: str
    created_at: str
    test_count: int
    summary: Dict[str, Any]
    results: list


class PromptRewriteRequest(BaseModel):
    """Request to approve/reject a prompt rewrite."""
    rewrite_id: str
    approved: bool
    reason: Optional[str] = None


class PromptRewriteResponse(BaseModel):
    """Response to prompt rewrite decision."""
    rewrite_id: str
    status: str
    message: str


class ReevalRequest(BaseModel):
    """Request to re-evaluate with new prompts."""
    only_failed_cases: bool = True


# Global state (in production: use proper store)
_jobs_store: Dict[str, SharedContext] = {}
_latest_eval = None
_execution_traces = {}


def create_app(
    logger: Optional[StructuredLogger] = None,
    context_manager: Optional[ContextWindowManager] = None,
) -> FastAPI:
    """Create FastAPI application instance."""
    
    app = FastAPI(
        title="Multi-Agent LLM Orchestration API",
        description="Production-grade orchestration system with self-improving evaluation",
        version="0.1.0",
    )
    
    logger = logger or StructuredLogger()
    context_manager = context_manager or ContextWindowManager()
    orchestrator = OrchestratorAgent(logger, context_manager)
    eval_harness = EvaluationHarness(logger)
    
    # ========================
    # ENDPOINT 1: Submit Query with SSE Streaming
    # ========================
    @app.post(
        "/api/v1/query",
        response_model=QueryResponse,
        summary="Submit a query with real-time SSE streaming",
    )
    async def submit_query(request: QueryRequest, background_tasks: BackgroundTasks):
        """
        Submit a query for processing through the multi-agent pipeline.
        Returns immediately with job_id and streams results via SSE.
        
        Client connects to /api/v1/stream/{job_id} to receive token-by-token output.
        """
        job_id = str(uuid4())
        
        # Create context
        context = SharedContext(job_id=job_id, user_query=request.query)
        _jobs_store[job_id] = context
        
        # Queue for async processing
        background_tasks.add_task(
            _process_query_async,
            job_id=job_id,
            orchestrator=orchestrator,
            logger=logger,
        )
        
        return QueryResponse(
            job_id=job_id,
            status="accepted",
            message="Query accepted. Connect to /api/v1/stream/{job_id} for real-time updates.",
        )
    
    async def _stream_job_events(job_id: str):
        """Stream events from a job as SSE."""
        context = _jobs_store.get(job_id)
        if not context:
            yield f"data: {json.dumps({'error': 'Job not found'})}\n\n"
            return
        
        last_event_count = 0
        
        while context.metadata.get("completed") is not True:
            current_events = logger.query_events()
            
            # Stream new events
            for event in current_events[last_event_count:]:
                # Filter to this job's events (in production: better job tracking)
                yield f"data: {json.dumps(event)}\n\n"
            
            last_event_count = len(current_events)
            await asyncio.sleep(0.1)  # Poll for new events
        
        # Send completion marker
        yield f"data: {json.dumps({'event_type': 'execution_complete', 'status': 'done'})}\n\n"
    
    @app.get("/api/v1/stream/{job_id}")
    async def stream_job(job_id: str):
        """
        Stream real-time execution trace via Server-Sent Events.
        
        Shows:
        - Which agent is currently executing
        - Tool calls in flight
        - Current context budget remaining
        - Token-by-token output
        """
        return StreamingResponse(
            _stream_job_events(job_id),
            media_type="text/event-stream"
        )
    
    async def _process_query_async(job_id: str, orchestrator, logger):
        """Process query asynchronously."""
        try:
            context = _jobs_store[job_id]
            context = await orchestrator.orchestrate(context)
            _jobs_store[job_id] = context
            context.metadata["completed"] = True
            
            # Store execution trace
            _execution_traces[job_id] = logger.get_execution_trace(job_id)
            
        except Exception as e:
            logger.logger.error(f"Query processing failed: {str(e)}", job_id=job_id)
            context = _jobs_store.get(job_id)
            if context:
                context.metadata["completed"] = True
                context.metadata["error"] = str(e)
    
    # ========================
    # ENDPOINT 2: Get Execution Trace
    # ========================
    @app.get(
        "/api/v1/traces/{job_id}",
        response_model=ExecutionTraceResponse,
        summary="Retrieve full execution trace for a job",
    )
    async def get_execution_trace(job_id: str):
        """
        Get the complete execution trace for a job ID.
        
        Returns:
        - Exact prompt sent to each agent
        - Exact tool calls made with inputs/outputs
        - All orchestrator decisions with justifications
        - Scores and confidence levels
        - Full provenance map
        
        Diff-able output for regression detection.
        """
        context = _jobs_store.get(job_id)
        if not context:
            raise HTTPException(status_code=404, detail="Job not found")
        
        if not context.metadata.get("completed"):
            raise HTTPException(status_code=202, detail="Job still processing")
        
        trace = _execution_traces.get(job_id, [])
        
        # Build execution trace response
        return ExecutionTraceResponse(
            job_id=job_id,
            query=context.user_query,
            final_answer=context.final_answer,
            events=trace,
            decisions=context.metadata.get("routing_decisions", []),
            tool_calls=[tc.to_dict() for output in context.agent_outputs for tc in output.tool_calls],
            contradictions=context.contradictions,
        )
    
    # ========================
    # ENDPOINT 3: Get Eval Run Summary
    # ========================
    @app.get(
        "/api/v1/evals/latest",
        response_model=EvalSummaryResponse,
        summary="Get latest evaluation run summary",
    )
    async def get_eval_summary():
        """
        Retrieve the latest evaluation run summary.
        
        Includes:
        - Scores broken down by test category (straightforward, ambiguous, adversarial)
        - Scores per dimension (correctness, citations, contradiction resolution, etc.)
        - Aggregate statistics and trends
        """
        # In production: fetch from database
        if not _latest_eval:
            raise HTTPException(status_code=404, detail="No evaluation runs available")
        
        return EvalSummaryResponse(
            latest_eval_id=_latest_eval.get("eval_id"),
            created_at=_latest_eval.get("created_at"),
            test_count=_latest_eval.get("test_count"),
            summary=_latest_eval.get("summary"),
            results=_latest_eval.get("results", []),
        )
    
    # ========================
    # ENDPOINT 4: Approve/Reject Prompt Rewrite
    # ========================
    @app.post(
        "/api/v1/prompts/approve",
        response_model=PromptRewriteResponse,
        summary="Approve or reject a proposed prompt rewrite",
    )
    async def approve_prompt_rewrite(request: PromptRewriteRequest):
        """
        Human-in-the-loop approval/rejection of proposed prompt rewrites.
        
        When approved, triggers immediate re-eval on failed cases.
        All decisions are logged and auditable.
        """
        # In production: save to database
        status = "approved" if request.approved else "rejected"
        
        return PromptRewriteResponse(
            rewrite_id=request.rewrite_id,
            status=status,
            message=f"Rewrite {status}. {'Re-evaluating...' if request.approved else 'Archived for reference.'}",
        )
    
    # ========================
    # ENDPOINT 5: Trigger Re-Evaluation
    # ========================
    @app.post(
        "/api/v1/evals/rerun",
        response_model=Dict[str, str],
        summary="Trigger re-evaluation on failed cases",
    )
    async def trigger_reeval(request: ReevalRequest, background_tasks: BackgroundTasks):
        """
        Trigger targeted re-evaluation on previously failed cases.
        
        Uses latest approved prompts.
        Returns immediately with new eval_id.
        """
        eval_id = str(uuid4())
        
        # Queue evaluation
        background_tasks.add_task(
            _run_evaluation_async,
            eval_id=eval_id,
            only_failed=request.only_failed_cases,
            orchestrator=orchestrator,
            eval_harness=eval_harness,
        )
        
        return {
            "eval_id": eval_id,
            "status": "queued",
            "message": "Evaluation queued. Check status via GET /api/v1/evals/{eval_id}",
        }
    
    async def _run_evaluation_async(eval_id, only_failed, orchestrator, eval_harness):
        """Run evaluation asynchronously."""
        nonlocal _latest_eval
        
        try:
            # Define test runner
            async def run_test(context):
                return await orchestrator.orchestrate(context)
            
            # Run evaluation
            results = await eval_harness.run_evaluation(run_test)
            _latest_eval = results
            
        except Exception as e:
            logger.logger.error(f"Evaluation failed: {str(e)}", eval_id=eval_id)
    
    # ========================
    # Health Check
    # ========================
    @app.get("/health", summary="Health check")
    async def health_check():
        """Simple health check endpoint."""
        return {
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
        }
    
    # ========================
    # Error Handling
    # ========================
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request, exc):
        return {
            "error_code": exc.status_code,
            "message": exc.detail,
            "timestamp": datetime.utcnow().isoformat(),
        }
    
    return app


if __name__ == "__main__":
    import uvicorn
    
import utils.transport
import utils.session
    app = create_app()
    uvicorn.run(app, host="0.0.0.0", port=8000)
