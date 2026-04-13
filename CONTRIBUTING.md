# Contributing to Power BI Report Dependency Analyzer

Thank you for your interest in contributing! This document provides guidelines and instructions for contributing to the project.

## Code of Conduct

Be respectful, inclusive, and professional in all interactions.

## Getting Started

### Prerequisites

- Python 3.10+
- UV package manager
- Git

### Setup Development Environment

```bash
# Clone the repository
git clone https://github.com/your-org/pbir-rda.git
cd pbir-rda

# Sync dependencies with UV
uv sync

# Activate the virtual environment (optional)
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

## Development Workflow

### 1. Create a Feature Branch

```bash
git checkout -b feature/your-feature-name
```

### 2. Make Changes

- Follow PEP 8 style guidelines
- Add docstrings to functions and classes
- Write tests for new functionality
- Update documentation as needed

### 3. Run Tests

```bash
uv run pytest
```

### 4. Code Quality

```bash
# Format code with black
uv run black src tests

# Lint with ruff
uv run ruff check src tests

# Fix linting issues automatically
uv run ruff check --fix src tests
```

### 5. Commit and Push

```bash
git add .
git commit -m "feat: description of changes"
git push origin feature/your-feature-name
```

### 6. Create Pull Request

Push your branch and create a PR with:

- Clear title describing the changes
- Description of what and why
- Reference to any related issues

## Project Structure

```text
src/pbi_dependency_analyzer/
├── __init__.py          # Package exports
├── analyzer.py          # Core analysis engine
├── cli.py               # Command-line interface
├── models.py            # Output dataclasses
├── reader.py            # Lazy PBIR reader with caching
├── formatters.py        # Text/markdown renderers
├── tmdl_parser.py       # TMDL semantic model parser
└── tmdl_normalizer.py   # TMDL diff normalization helpers

tests/
├── test_analyzer.py     # Core analyzer test suite
└── test_impact.py       # TMDL parser and impact analysis tests
```

## Adding Features

### Adding a New Analysis Method

1. Add the method to `PowerBIReportAnalyzer` class in `analyzer.py`
2. Document with docstrings
3. Add corresponding tests in `tests/test_analyzer.py`
4. Update `README.md` if it affects user-facing functionality

### Modifying CLI

1. Update `cli.py` with new arguments/options
2. Update the help text
3. Update `README.md` usage examples
4. Add tests for new CLI functionality

## Testing

### Running Tests

```bash
# Run all tests
uv run pytest

# Run specific test file
uv run pytest tests/test_analyzer.py

# Run with verbose output
uv run pytest -v

# Run with coverage
uv run pytest --cov=src
```

### Writing Tests

```python
import pytest
from pbi_dependency_analyzer import PowerBIReportAnalyzer

def test_feature_name():
    """Test description."""
    # Arrange
    analyzer = PowerBIReportAnalyzer("path/to/report")

    # Act
    result = analyzer.analyze()

    # Assert
    assert result is not None
```

## Documentation

- Update docstrings when modifying functions
- Keep `README.md` synchronized with changes
- Document breaking changes
- Include examples for new features

## Performance Considerations

- The analyzer should handle large reports (100+ pages)
- Use generators for memory efficiency where possible
- Profile performance using `uv run python -m cProfile`

## Reporting Issues

Please open a GitHub issue and include:

- Clear description of the issue
- Steps to reproduce
- Expected vs actual behavior
- Report path (sanitized of any sensitive data)
- Python version and OS

## Release Process

1. Update version in `src/pbi_dependency_analyzer/__init__.py`
2. Update `pyproject.toml` version
3. Update CHANGELOG (if exists)
4. Create release notes
5. Tag release: `git tag v0.x.0`
6. Build: `uv build`

## License

By contributing, you agree that your contributions will be licensed under the same license as the project (MIT).
