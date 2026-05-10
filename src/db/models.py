"""
Database models for storing evaluation runs, prompts, job history, and audit logs.
"""

from sqlalchemy import Column, String, Integer, Float, DateTime, JSON, Boolean, ForeignKey, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime


Base = declarative_base()


class ExecutionJob(Base):
    """Record of a pipeline execution (job)."""
    __tablename__ = "execution_jobs"
    
    job_id = Column(String(36), primary_key=True)
    user_query = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Final result
    final_answer = Column(Text, nullable=True)
    status = Column(String(20), default="pending")  # pending, running, complete, failed
    
    # Metadata
    execution_context = Column(JSON)  # Full context as JSON
    metadata = Column(JSON)  # Additional metadata
    
    # Relations
    tool_calls = relationship("ToolCallLog", back_populates="job")
    prompts_used = relationship("PromptUsage", back_populates="job")


class ToolCallLog(Base):
    """Log of every tool call made during execution."""
    __tablename__ = "tool_call_logs"
    
    call_id = Column(String(36), primary_key=True)
    job_id = Column(String(36), ForeignKey("execution_jobs.job_id"), nullable=False)
    
    agent_id = Column(String(100), nullable=False)
    tool_name = Column(String(100), nullable=False)
    
    input_data = Column(JSON, nullable=False)
    output_data = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    error_code = Column(String(50), nullable=True)
    
    latency_ms = Column(Float, nullable=False)
    retry_count = Column(Integer, default=0)
    was_accepted = Column(Boolean, default=False)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    job = relationship("ExecutionJob", back_populates="tool_calls")


class EvaluationRun(Base):
    """Record of an evaluation run with all test cases."""
    __tablename__ = "evaluation_runs"
    
    eval_id = Column(String(36), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Configuration
    test_set_version = Column(String(50), nullable=False)
    prompt_versions = Column(JSON)  # Map of agent -> prompt version
    
    # Results
    results = Column(JSON)  # All test case results
    summary = Column(JSON)  # Summary statistics by dimension
    
    metadata = Column(JSON)  # Additional metadata


class TestCase(Base):
    """Test case definition."""
    __tablename__ = "test_cases"
    
    case_id = Column(String(36), primary_key=True)
    category = Column(String(50), nullable=False)  # straightforward, ambiguous, adversarial
    
    query = Column(Text, nullable=False)
    expected_answer = Column(Text, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    metadata = Column(JSON)


class EvaluationScore(Base):
    """Score for a test case across all dimensions."""
    __tablename__ = "evaluation_scores"
    
    score_id = Column(String(36), primary_key=True)
    eval_id = Column(String(36), ForeignKey("evaluation_runs.eval_id"), nullable=False)
    case_id = Column(String(36), ForeignKey("test_cases.case_id"), nullable=False)
    
    # Scores by dimension
    answer_correctness = Column(Float)  # 0.0-1.0
    citation_accuracy = Column(Float)
    contradiction_resolution = Column(Float)
    tool_efficiency = Column(Float)
    budget_compliance = Column(Float)
    critique_agreement = Column(Float)
    
    # Justifications
    correctness_justification = Column(Text)
    citation_justification = Column(Text)
    contradiction_justification = Column(Text)
    efficiency_justification = Column(Text)
    compliance_justification = Column(Text)
    critique_justification = Column(Text)
    
    average_score = Column(Float)  # Mean of all dimensions
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PromptVersion(Base):
    """Version of an agent's prompt."""
    __tablename__ = "prompt_versions"
    
    version_id = Column(String(36), primary_key=True)
    agent_id = Column(String(100), nullable=False)
    
    prompt_text = Column(Text, nullable=False)
    version_number = Column(Integer, nullable=False)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    approved = Column(Boolean, default=False)
    approval_date = Column(DateTime, nullable=True)
    
    metadata = Column(JSON)


class PromptRewrite(Base):
    """Proposed prompt rewrite from meta-agent."""
    __tablename__ = "prompt_rewrites"
    
    rewrite_id = Column(String(36), primary_key=True)
    eval_id = Column(String(36), ForeignKey("evaluation_runs.eval_id"), nullable=False)
    
    agent_id = Column(String(100), nullable=False)
    original_version_id = Column(String(36), ForeignKey("prompt_versions.version_id"), nullable=False)
    
    original_prompt = Column(Text, nullable=False)
    proposed_prompt = Column(Text, nullable=False)
    
    # Justification
    improvement_reasoning = Column(Text, nullable=False)
    expected_improvement = Column(Float)  # Expected % improvement
    
    # Diff
    diff = Column(JSON)  # Structured diff of changes
    
    # Decision
    status = Column(String(20), default="pending")  # pending, approved, rejected, applied
    decision_date = Column(DateTime, nullable=True)
    decision_reason = Column(Text, nullable=True)
    
    # Results if applied
    reeval_results = Column(JSON)  # Results from re-eval with new prompt
    actual_improvement = Column(Float)  # Actual % improvement after applying
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PromptUsage(Base):
    """Record of which prompt version was used in a job."""
    __tablename__ = "prompt_usage"
    
    usage_id = Column(String(36), primary_key=True)
    job_id = Column(String(36), ForeignKey("execution_jobs.job_id"), nullable=False)
    
    agent_id = Column(String(100), nullable=False)
    version_id = Column(String(36), ForeignKey("prompt_versions.version_id"), nullable=False)
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    job = relationship("ExecutionJob", back_populates="prompts_used")


class ExecutionTrace(Base):
    """Full execution trace for debugging and reproducibility."""
    __tablename__ = "execution_traces"
    
    trace_id = Column(String(36), primary_key=True)
    job_id = Column(String(36), ForeignKey("execution_jobs.job_id"), nullable=False, unique=True)
    
    # Complete trace
    events = Column(JSON)  # Full list of all events
    decisions = Column(JSON)  # All orchestrator decisions
    contradictions = Column(JSON)  # All detected contradictions
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PolicyViolation(Base):
    """Log of policy violations (budget overflows, etc.)."""
    __tablename__ = "policy_violations"
    
    violation_id = Column(String(36), primary_key=True)
    job_id = Column(String(36), ForeignKey("execution_jobs.job_id"), nullable=False)
    
    agent_id = Column(String(100), nullable=False)
    violation_type = Column(String(50), nullable=False)  # budget_overflow, unsafe_tool, etc.
    
    details = Column(JSON)  # Exception details
    
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
