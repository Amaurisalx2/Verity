# Review sandbox image (plan 7.4, 14.2): common scientific Python packages only. No R in this build.
# Build with `sei build-sandbox`. The container is run by sei/checks/code_runner.py with no network,
# a read-only root filesystem, all capabilities dropped and a non-root user.
FROM python:3.12-slim
RUN pip install --no-cache-dir numpy pandas scipy statsmodels scikit-learn matplotlib openpyxl seaborn \
    && useradd --uid 65534 --no-create-home --shell /usr/sbin/nologin sandbox 2>/dev/null || true
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg HOME=/tmp MPLCONFIGDIR=/tmp
WORKDIR /work
