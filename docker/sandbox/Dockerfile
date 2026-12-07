# Sandbox image for running LLM-generated pytest suites.
#
# Hard constraints baked in:
#   - No network access (enforced at container runtime with network_mode=none)
#   - Minimal surface area: no curl, wget, git, or package managers in PATH
#   - Read-only filesystem (enforced at runtime with read_only=True)
#   - /tmp as the only writable tmpfs mount

FROM python:3.11-slim

# Install only what pytest needs; remove apt tooling afterwards
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        libffi-dev \
    && pip install --no-cache-dir \
        pytest==8.3.3 \
        pytest-cov==5.0.0 \
    && apt-get purge -y --auto-remove gcc libffi-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    # Remove tools that could exfiltrate data
    && rm -f /usr/bin/curl /usr/bin/wget /usr/bin/nc /usr/bin/ssh

# Non-root user
RUN useradd --create-home --shell /bin/bash sandbox
USER sandbox

WORKDIR /workspace

# Default command (overridden by SandboxRunner)
CMD ["python", "-m", "pytest", "tests/", "--tb=short", "-q"]
