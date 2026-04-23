.PHONY: install test run clean

# Install the package and dev dependencies
install:
	pip install -e ".[dev]"

# Run the full test suite
test:
	pytest tests/ -v

# Start the web UI locally (http://127.0.0.1:3000)
run:
	python -m coinsmith.web.app

# Remove build artifacts
clean:
	rm -rf *.egg-info UNKNOWN.egg-info .pytest_cache __pycache__
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
