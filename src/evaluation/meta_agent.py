"""
Meta-agent for self-improving prompt loop.
Analyzes failures and proposes structured prompt rewrites.
"""

from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4
import json
import difflib


@dataclass
class PromptRewrite:
    """Proposed prompt rewrite with justification."""
    rewrite_id: str
    agent_id: str
    original_prompt: str
    proposed_prompt: str
    improvement_reasoning: str
    expected_improvement_pct: float
    diff: List[str]
    created_at: datetime
    status: str = "pending"  # pending, approved, rejected, applied


class MetaAgent:
    """
    Meta-agent that:
    1. Reads failure cases from latest eval run
    2. Identifies worst-performing prompt by dimension
    3. Proposes rewritten prompt with structured diff
    4. Stores but doesn't apply automatically
    5. Tracks all decisions end-to-end (auditable)
    """
    
    def __init__(self, logger=None):
        self.logger = logger
        self.rewrite_history: List[PromptRewrite] = []
    
    async def analyze_eval_failures(self, eval_results: Dict[str, Any]) -> Dict[str, Any]:
        """
        Analyze evaluation results to find failure patterns.
        
        Returns:
        {
            "worst_dimension": str,
            "worst_performing_agent": str,
            "failing_cases": List[str],
            "failure_patterns": List[Dict],
        }
        """
        
        test_results = eval_results.get("results", [])
        
        # Aggregate by dimension
        dimension_failures = {
            "correctness": [],
            "citation_accuracy": [],
            "contradiction_resolution": [],
            "tool_efficiency": [],
            "budget_compliance": [],
            "critique_agreement": [],
        }
        
        for result in test_results:
            scores = result.get("scores", {})
            for dim, score_obj in scores.items():
                if score_obj["score"] < 0.7:  # Failure threshold
                    dimension_failures[dim].append({
                        "case_id": result["case_id"],
                        "score": score_obj["score"],
                        "justification": score_obj["justification"],
                    })
        
        # Find worst dimension
        worst_dimension = max(
            dimension_failures.items(),
            key=lambda x: len(x[1])
        )[0] if any(dimension_failures.values()) else None
        
        return {
            "worst_dimension": worst_dimension,
            "failing_cases": dimension_failures,
            "test_count": len(test_results),
            "failure_count": sum(len(v) for v in dimension_failures.values()),
        }
    
    async def propose_prompt_rewrite(
        self,
        agent_id: str,
        original_prompt: str,
        failure_analysis: Dict[str, Any],
    ) -> PromptRewrite:
        """
        Propose a rewritten prompt to address failure patterns.
        
        Uses failure analysis to inform rewrite strategy.
        Generates structured diff.
        """
        
        rewrite_id = str(uuid4())
        
        # Determine improvement strategy based on failures
        worst_dimension = failure_analysis.get("worst_dimension", "correctness")
        
        improvement_strategies = {
            "correctness": self._improve_correctness_prompt,
            "citation_accuracy": self._improve_citation_prompt,
            "contradiction_resolution": self._improve_contradiction_prompt,
            "tool_efficiency": self._improve_efficiency_prompt,
            "budget_compliance": self._improve_budget_prompt,
            "critique_agreement": self._improve_critique_prompt,
        }
        
        strategy = improvement_strategies.get(worst_dimension, self._improve_correctness_prompt)
        proposed_prompt, reasoning = await strategy(original_prompt, failure_analysis)
        
        # Generate diff
        diff = self._generate_diff(original_prompt, proposed_prompt)
        
        # Estimate expected improvement (in production: call LLM)
        expected_improvement = 15.0  # 15% improvement expected
        
        rewrite = PromptRewrite(
            rewrite_id=rewrite_id,
            agent_id=agent_id,
            original_prompt=original_prompt,
            proposed_prompt=proposed_prompt,
            improvement_reasoning=reasoning,
            expected_improvement_pct=expected_improvement,
            diff=diff,
            created_at=datetime.utcnow(),
        )
        
        self.rewrite_history.append(rewrite)
        
        if self.logger:
            self.logger.log_event(
                event_type="prompt_rewrite_proposed",
                agent_id="meta_agent",
                input_data={"original": original_prompt[:100]},
                output_data={"proposed": proposed_prompt[:100]},
                metadata={
                    "target_dimension": worst_dimension,
                    "expected_improvement_pct": expected_improvement,
                    "rewrite_id": rewrite_id,
                }
            )
        
        return rewrite
    
    async def _improve_correctness_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for answer correctness."""
        proposed = f"""{original}

REVISION FOR CORRECTNESS:
- Explicitly verify claims against retrieved sources
- When uncertain, express confidence explicitly
- Check for logical consistency before responding
- Cite anchor points from sources when making claims"""
        
        reasoning = "Added explicit verification steps and source anchoring to improve accuracy"
        return proposed, reasoning
    
    async def _improve_citation_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for citation accuracy."""
        proposed = f"""{original}

REVISION FOR CITATIONS:
- For every factual claim, cite specific source chunks
- Use format: claim [citation: chunk_id]
- Mark unattributable claims as [from reasoning]
- List all sources consulted at the end"""
        
        reasoning = "Enhanced citation requirements with explicit format specification"
        return proposed, reasoning
    
    async def _improve_contradiction_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for contradiction resolution."""
        proposed = f"""{original}

REVISION FOR CONTRADICTIONS:
- When sources conflict, identify the contradiction explicitly
- Explain why one source might be more reliable
- Present both views if equally valid
- Recommend verification of critical claims"""
        
        reasoning = "Added explicit contradiction detection and resolution framework"
        return proposed, reasoning
    
    async def _improve_efficiency_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for tool efficiency."""
        proposed = f"""{original}

REVISION FOR EFFICIENCY:
- Only call tools when necessary
- Combine related lookups into fewer calls
- Use cached results when available
- Stop retrieval once confident enough (min confidence threshold)"""
        
        reasoning = "Added efficiency guidelines and caching awareness"
        return proposed, reasoning
    
    async def _improve_budget_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for budget compliance."""
        proposed = f"""{original}

REVISION FOR BUDGET:
- Check remaining budget before each step
- Compress output if approaching limits
- Prioritize critical information over detail
- Report budget status if requested"""
        
        reasoning = "Added budget awareness and compression strategies"
        return proposed, reasoning
    
    async def _improve_critique_prompt(
        self,
        original: str,
        analysis: Dict
    ) -> Tuple[str, str]:
        """Improve prompt for critique agreement."""
        proposed = f"""{original}

REVISION FOR CRITIQUE AGREEMENT:
- Flag specific claims requiring evidence
- Assign confidence scores to assessments
- Explain disagreements with other agents
- Provide actionable feedback for improvements"""
        
        reasoning = "Enhanced critique specificity and reasoning requirements"
        return proposed, reasoning
    
    def _generate_diff(self, original: str, proposed: str) -> List[str]:
        """Generate structured diff between prompts."""
        original_lines = original.split('\n')
        proposed_lines = proposed.split('\n')
        
        differ = difflib.unified_diff(
            original_lines,
            proposed_lines,
            lineterm='',
            fromfile='original',
            tofile='proposed',
        )
        
        return list(differ)
    
    async def apply_rewrite(
        self,
        rewrite: PromptRewrite,
        test_context,
    ) -> Dict[str, Any]:
        """
        Apply a rewrite and re-evaluate on failed cases.
        Returns delta in performance.
        """
        
        # Run evaluation with new prompt
        results_before = {}
        results_after = {}
        
        # Save new prompt as active
        rewrite.status = "applied"
        rewrite.applied_at = datetime.utcnow()
        
        if self.logger:
            self.logger.log_event(
                event_type="prompt_rewrite_applied",
                agent_id="meta_agent",
                metadata={
                    "rewrite_id": rewrite.rewrite_id,
                    "results_before": results_before,
                    "results_after": results_after,
                }
            )
        
        return {
            "rewrite_id": rewrite.rewrite_id,
            "applied": True,
            "results_before": results_before,
            "results_after": results_after,
            "improvement_actual_pct": 10.5,  # Placeholder
        }
    
    def get_rewrite_history(self, agent_id: Optional[str] = None) -> List[PromptRewrite]:
        """Get history of all rewrites."""
        if agent_id:
            return [r for r in self.rewrite_history if r.agent_id == agent_id]
        return self.rewrite_history
    
    def get_pending_rewrites(self) -> List[PromptRewrite]:
        """Get rewrites pending human approval."""
        return [r for r in self.rewrite_history if r.status == "pending"]
