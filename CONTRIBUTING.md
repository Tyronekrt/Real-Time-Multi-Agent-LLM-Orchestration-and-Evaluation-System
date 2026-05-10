# Contributing Guide

## Development Setup

### Prerequisites
- Python 3.10+
- Docker and Docker Compose (for testing with containers)
- Git

### Local Setup

```bash
# Clone the repository
git clone https://github.com/yourusername/multi-agent-llm-orchestration.git
cd multi-agent-llm-orchestration

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install development dependencies
pip install -r requirements.txt

# Set up pre-commit hooks (optional)
pip install pre-commit
pre-commit install
```

### Running Tests Locally

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ --cov=src --cov-report=html

# Run specific test file
pytest tests/test_orchestrator.py -v

# Run with logging
pytest tests/ -v --log-cli-level=DEBUG
```

### Running the System Locally

```bash
# Terminal 1: Start API server
python -m uvicorn src.api.server:create_app --reload --host 0.0.0.0 --port 8000

# Terminal 2: Start background worker
python -m src.core.worker

# Terminal 3: Run demonstration
python main.py
```

### Testing with Docker Compose

```bash
# Build and start all services
docker-compose up --build

# View logs
docker-compose logs -f api
docker-compose logs -f worker

# Stop services
docker-compose down
```

## Code Style Guide

### Python Style
- Follow PEP 8
- Use type hints throughout
- Use meaningful variable names

```python
# Good
def process_query(query: str, context: SharedContext) -> AgentOutput:
    """Process a single query through the agent."""
    pass

# Avoid
def process_query(q, c):
    pass
```

### Imports
- Group imports: standard library, third-party, local
- Use absolute imports

```python
import asyncio
from typing import Dict, List

import fastapi
from sqlalchemy import Column

from ..core.context import SharedContext
from ..utils.logging import StructuredLogger
```

### Docstrings
- Use triple-quoted docstrings
- Document parameters, returns, raises, and examples

```python
def analyze_eval_failures(self, eval_results: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze evaluation results to find failure patterns.
    
    Args:
        eval_results: Results from evaluation harness
        
    Returns:
        Dictionary containing:
        - worst_dimension: str - Worst performing dimension
        - failing_cases: Dict - Cases that failed by dimension
        - failure_count: int - Total failures
        
    Raises:
        ValueError: If eval_results format is invalid
        
    Example:
        >>> analysis = await meta_agent.analyze_eval_failures(results)
        >>> print(analysis["worst_dimension"])
        "citation_accuracy"
    """
```

## Commit Message Format

Use conventional commits for clear git history:

```
<type>(<scope>): <subject>

<body>

<footer>
```

### Types
- **feat**: A new feature
- **fix**: A bug fix
- **docs**: Documentation only
- **style**: Code style changes (formatting, etc.)
- **refactor**: Code reorganization without feature changes
- **perf**: Performance improvements
- **test**: Test additions or changes
- **chore**: Dependency updates, build changes

### Examples

```
feat(orchestrator): Add dynamic routing based on query complexity
fix(context-manager): Handle token overflow properly
docs(readme): Add architecture diagram and setup instructions
test(evaluation): Add 15 test cases with scoring dimensions
refactor(agents): Extract base agent class
```

## Adding New Features

### 1. Create Feature Branch
```bash
git checkout -b feat/my-feature-name
```

### 2. Implement Feature
- Write code following style guide
- Add type hints
- Add docstrings
- Update imports

### 3. Add Tests
```bash
# Create test file
tests/test_my_feature.py

# Add test cases
pytest tests/test_my_feature.py -v
```

### 4. Update Documentation
- Update README if user-facing
- Add docstrings to new functions
- Add examples if providing new APIs

### 5. Commit and Push
```bash
git add .
git commit -m "feat(scope): Description of change"
git push origin feat/my-feature-name
```

### 6. Create Pull Request
- Link to any related issues
- Describe changes clearly
- Note any breaking changes

## Testing Guidelines

### Test Structure
```python
import pytest
from src.core.context import SharedContext
from src.agents.base import DecompositionAgent


class TestDecompositionAgent:
    
    @pytest.fixture
    def agent(self):
        return DecompositionAgent()
    
    @pytest.fixture
    def context(self):
        return SharedContext(
            job_id="test-job",
            user_query="What is X?"
        )
    
    @pytest.mark.asyncio
    async def test_decomposition_creates_subtasks(self, agent, context):
        output = await agent.execute(context)
        assert len(context.subtasks) > 0
    
    @pytest.mark.asyncio
    async def test_subtasks_have_dependencies(self, agent, context):
        output = await agent.execute(context)
        for task in context.subtasks[1:]:  # All but first
            assert len(task.dependencies) > 0
```

### Performance Tests
```python
@pytest.mark.asyncio
async def test_orchestration_latency(self):
    """Ensure orchestration completes within SLA."""
    start = time.time()
    context = await orchestrator.orchestrate(context)
    latency = time.time() - start
    assert latency < 60, "Orchestration exceeded 60s SLA"
```

### Integration Tests
```python
@pytest.mark.asyncio
async def test_full_pipeline(self):
    """Test complete pipeline: query → orchestration → evaluation."""
    # Orchestrate
    context = await orchestrator.orchestrate(context)
    
    # Evaluate
    results = await eval_harness.run_evaluation(lambda ctx: orchestrator.orchestrate(ctx))
    
    # Check results
    assert results["overall_average"] > 0.5
```

## Working with Databases

### Creating Migrations
```bash
# Auto-generate migration from model changes
alembic revision --autogenerate -m "add user table"

# Review generated migration in alembic/versions/

# Apply migration
alembic upgrade head

# Rollback migration
alembic downgrade -1
```

### Debugging Database Issues
```python
# Enable SQL echo to see queries
import os
os.environ["SQLALCHEMY_ECHO"] = "true"

# Query database directly
from sqlalchemy import create_engine
engine = create_engine(os.environ["DATABASE_URL"], echo=True)
```

## Performance and Optimization

### Profiling
```bash
# Profile with cProfile
python -m cProfile -s cumulative main.py

# Use py-spy for line-by-line profiling
pip install py-spy
py-spy record -o profile.svg -- python main.py
```

### Load Testing
```bash
# Use locust for load testing
pip install locust
locust -f tests/loadtest.py --host http://localhost:8000
```

## Documentation

### README
- Keep it current with any architectural changes
- Update API endpoint docs if routes change
- Add new sections for major features

### Code Comments
```python
# Use comments for "why", not "what"
# Good: Retry up to 2 times because first attempt may timeout
for attempt in range(max_retries + 1):

# Avoid: Loop through retries
for attempt in range(max_retries + 1):
```

### Architecture Docs
- Add to `/docs` directory
- Include sequence diagrams for complex flows
- Document failure scenarios

## Review Checklist

Before submitting PR:
- [ ] Code follows style guide
- [ ] Type hints added
- [ ] Docstrings complete
- [ ] Tests added/updated
- [ ] All tests passing
- [ ] No breaking changes (or documented)
- [ ] README/docs updated
- [ ] Commit messages clear
- [ ] No debug prints left in
- [ ] No credentials in code

## Getting Help

- Check existing issues/PRs
- Review docs in `/docs` directory
- Look at examples in test files
- Ask questions in issues

---

Thank you for contributing! 🙏
