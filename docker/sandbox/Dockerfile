# Review sandbox image (plan 7.4, 14.2): common scientific Python packages and R with the usual statistics packages.
# Build with `sei build-sandbox`. The container is run by sei/checks/code_runner.py with no network,
# a read-only root filesystem, all capabilities dropped and a non-root user.
FROM python:3.12-slim
# R from Debian, with the packages scripts in papers most often load (there is no network when a script runs, so a package
# that is not here makes that script "could not be run: package not available")
RUN apt-get update && apt-get install -y --no-install-recommends r-base-core r-recommended \
    r-cran-dplyr r-cran-tidyr r-cran-ggplot2 r-cran-readr r-cran-readxl r-cran-data.table r-cran-lme4 r-cran-broom \
    r-cran-stringr r-cran-purrr r-cran-tibble r-cran-jsonlite r-cran-car r-cran-lmertest r-cran-emmeans r-cran-metafor \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir numpy pandas scipy statsmodels scikit-learn matplotlib openpyxl seaborn \
    && useradd --uid 65534 --no-create-home --shell /usr/sbin/nologin sandbox 2>/dev/null || true
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg HOME=/tmp MPLCONFIGDIR=/tmp
WORKDIR /work
