"""
Background worker for async job processing.
Handles evaluation runs and other long-running tasks.
"""

import asyncio
import os
from typing import Optional
from datetime import datetime
import logging

from ..utils.logging import StructuredLogger, EventType
from ..core.orchestrator import OrchestratorAgent
from ..evaluation.harness import EvaluationHarness
from ..evaluation.meta_agent import MetaAgent
from ..core.context_manager import ContextWindowManager


logger = logging.getLogger(__name__)


class BackgroundWorker:
    """
    Background worker that:
    1. Processes evaluation runs
    2. Analyzes results for failures
    3. Proposes prompt rewrites
    4. Handles re-evaluation queues
    """
    
    def __init__(
        self,
        logger_instance: Optional[StructuredLogger] = None,
        context_manager: Optional[ContextWindowManager] = None,
    ):
        self.logger = logger_instance or StructuredLogger()
        self.context_manager = context_manager or ContextWindowManager()
        self.orchestrator = OrchestratorAgent(self.logger, self.context_manager)
        self.eval_harness = EvaluationHarness(self.logger)
        self.meta_agent = MetaAgent(self.logger)
        
        # Configuration
        self.batch_size = int(os.getenv("WORKER_BATCH_SIZE", "5"))
        self.poll_interval = int(os.getenv("WORKER_POLL_INTERVAL", "5"))
        self.enabled = os.getenv("WORKER_ENABLED", "true").lower() == "true"
    
    async def start(self):
        """Start the background worker loop."""
        if not self.enabled:
            logger.info("Background worker disabled")
            return
        
        logger.info(f"Background worker starting (batch_size={self.batch_size})")
        
        try:
            while True:
                await self._process_batch()
                await asyncio.sleep(self.poll_interval)
        except Exception as e:
            logger.error(f"Worker error: {str(e)}")
            # Restart after error
            await asyncio.sleep(10)
            await self.start()
    
    async def _process_batch(self):
        """Process a batch of pending jobs."""
        # In production: fetch from database
        # For now, this is a placeholder
        pass
    
    async def run_evaluation(self, eval_id: str, test_cases=None):
        """Run evaluation suite."""
        self.logger.logger.info(f"Evaluation started: {eval_id}")
        
        try:
            async def orchestrator_wrapper(context):
                return await self.orchestrator.orchestrate(context)
            
            results = await self.eval_harness.run_evaluation(
                orchestrator_wrapper,
                test_cases=test_cases
            )
            
            # Analyze failures
            failure_analysis = await self.meta_agent.analyze_eval_failures(results)
            
            # Propose rewrites
            if failure_analysis.get("worst_dimension"):
                agent_id = "general_agent"  # Could be more specific
                original_prompt = "Current system prompt"  # Get from storage
                
                rewrite = await self.meta_agent.propose_prompt_rewrite(
                    agent_id=agent_id,
                    original_prompt=original_prompt,
                    failure_analysis=failure_analysis,
                )
                
                self.logger.logger.info(
                    f"Prompt rewrite proposed: {rewrite.rewrite_id}",
                    dimension=failure_analysis["worst_dimension"]
                )
            
            return results
        
        except Exception as e:
            self.logger.logger.error(f"Evaluation failed: {str(e)}", eval_id=eval_id)
            raise
    
    async def apply_prompt_rewrite(self, rewrite_id: str):
        """Apply a human-approved prompt rewrite."""
        # Fetch rewrite from storage
        rewrite = None
        for r in self.meta_agent.get_rewrite_history():
            if r.rewrite_id == rewrite_id:
                rewrite = r
                break
        
        if not rewrite:
            raise ValueError(f"Rewrite not found: {rewrite_id}")
        
        if rewrite.status != "approved":
            raise ValueError(f"Rewrite not approved: {rewrite.status}")
        
        # Apply the rewrite
        self.logger.logger.info(f"Applying prompt rewrite: {rewrite_id}")
        
        # Re-evaluate on failed cases
        results = await self.run_evaluation(
            eval_id=f"{rewrite_id}_reeval",
            test_cases=None  # Would filter to failed cases
        )
        
        return results


async def main():
    """Main entry point for worker."""
    worker = BackgroundWorker()
    await worker.start()


if __name__ == "__main__":
    asyncio.run(main())
