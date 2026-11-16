"""
Main entry point for the multi-agent system.
Demonstrates full pipeline: orchestration → evaluation → prompt improvement.
"""

import asyncio
import sys
from uuid import uuid4

from src.core.context import SharedContext
from src.core.orchestrator import OrchestratorAgent
from src.evaluation.harness import EvaluationHarness
from src.evaluation.meta_agent import MetaAgent
from src.utils.logging import StructuredLogger
from src.core.context_manager import ContextWindowManager


import utils.transport
import utils.session
async def main():
    """Run a complete pipeline demonstration."""
    
    print("=" * 80)
    print("Multi-Agent LLM Orchestration System - Demonstration")
    print("=" * 80)
    print()
    
    # Initialize components
    logger = StructuredLogger()
    context_manager = ContextWindowManager()
    orchestrator = OrchestratorAgent(logger, context_manager)
    eval_harness = EvaluationHarness(logger)
    meta_agent = MetaAgent(logger)
    
    # ============ PHASE 1: Single Query ============
    print("[PHASE 1] Processing single query...")
    print("-" * 80)
    
    query = "What is the capital of France and why is it important?"
    job_id = str(uuid4())
    context = SharedContext(job_id=job_id, user_query=query)
    
    print(f"Query: {query}")
    print(f"Job ID: {job_id}")
    print()
    
    # Run orchestrator
    print("Executing orchestrator pipeline...")
    try:
        context = await orchestrator.orchestrate(context)
        
        print(f"✓ Orchestration complete")
        print(f"  - Final Answer: {context.final_answer}")
        print(f"  - Agents executed: {len(context.agent_outputs)}")
        print(f"  - Tool calls: {context.metadata.get('total_tool_calls', 0)}")
        print(f"  - Routing decisions: {len(context.metadata.get('routing_decisions', []))}")
        print()
        
    except Exception as e:
        print(f"✗ Orchestration failed: {str(e)}")
        return 1
    
    # ============ PHASE 2: Evaluation ============
    print("[PHASE 2] Running evaluation suite...")
    print("-" * 80)
    
    print("Running 15 test cases (5 straightforward, 5 ambiguous, 5 adversarial)...")
    
    try:
        # Define orchestrator wrapper
        async def orchestrator_wrapper(ctx):
            return await orchestrator.orchestrate(ctx)
        
        # Run evaluation
        eval_results = await eval_harness.run_evaluation(orchestrator_wrapper)
        
        # Print summary
        summary = eval_results.get("summary", {})
        
        print(f"✓ Evaluation complete")
        print(f"  - Overall average score: {summary.get('overall_average', 0):.2f}/1.0")
        print()
        
        # Print by dimension
        print("  Scores by dimension:")
        for dim, stats in summary.items():
            if dim != "categories" and dim != "overall_average":
                avg = stats.get("average", 0)
                print(f"    - {dim}: {avg:.2f}")
        print()
        
        # Print by category
        categories = summary.get("categories", {})
        print("  Tests by category:")
        for cat, info in categories.items():
            count = info.get("test_count", 0)
            print(f"    - {cat}: {count} tests")
        print()
        
    except Exception as e:
        print(f"✗ Evaluation failed: {str(e)}")
        return 1
    
    # ============ PHASE 3: Self-Improving Loop ============
    print("[PHASE 3] Self-improving prompt loop...")
    print("-" * 80)
    
    try:
        # Analyze failures
        print("Analyzing failure patterns...")
        failure_analysis = await meta_agent.analyze_eval_failures(eval_results)
        
        worst_dim = failure_analysis.get("worst_dimension")
        failure_count = failure_analysis.get("failure_count", 0)
        
        print(f"✓ Analysis complete")
        print(f"  - Worst dimension: {worst_dim}")
        print(f"  - Total failures: {failure_count}")
        print()
        
        # Propose rewrite
        if worst_dim:
            print("Proposing prompt rewrite...")
            
            original_prompt = "Current system prompt for general agent"
            rewrite = await meta_agent.propose_prompt_rewrite(
                agent_id="general_agent",
                original_prompt=original_prompt,
                failure_analysis=failure_analysis,
            )
            
            print(f"✓ Rewrite proposed (ID: {rewrite.rewrite_id[:8]}...)")
            print(f"  - Target dimension: {worst_dim}")
            print(f"  - Expected improvement: +{rewrite.expected_improvement_pct:.1f}%")
            print(f"  - Status: {rewrite.status}")
            print()
            
            # Show diff
            print("  Changes proposed:")
            for line in rewrite.diff[:5]:  # Show first 5 diff lines
                print(f"    {line}")
            if len(rewrite.diff) > 5:
                print(f"    ... ({len(rewrite.diff) - 5} more lines)")
            print()
    
    except Exception as e:
        print(f"✗ Self-improving loop failed: {str(e)}")
        return 1
    
    # ============ Summary ============
    print("=" * 80)
    print("Demonstration Complete")
    print("=" * 80)
    print()
    print("Summary:")
    print("  ✓ Single query processed through multi-agent orchestrator")
    print("  ✓ Evaluation suite ran across 15 test cases")
    print("  ✓ Failure patterns analyzed and prompt rewrite proposed")
    print("  ✓ All components working correctly")
    print()
    print("Next steps:")
    print("  1. Approve prompt rewrite via /api/v1/prompts/approve")
    print("  2. Trigger re-eval via /api/v1/evals/rerun")
    print("  3. Check execution traces via /api/v1/traces/{job_id}")
    print("  4. Monitor real-time streaming via /api/v1/stream/{job_id}")
    print()
    
    return 0


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n\nFatal error: {str(e)}")
        sys.exit(1)
