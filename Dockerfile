FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UNSHEET_DISABLE_INBOX=1
WORKDIR /app
COPY unsheet/*.py unsheet/
COPY web/*.js web/*.css web/index.html web/
COPY examples/datasets/recording.csv examples/datasets/formula.csv examples/datasets/advanced.csv examples/datasets/territories.csv examples/datasets/tiers.csv examples/datasets/stock.csv examples/datasets/thresholds.csv examples/datasets/
COPY examples/expected_outputs/recording.csv examples/expected_outputs/formula.csv examples/expected_outputs/excel.csv examples/expected_outputs/complex.csv examples/expected_outputs/advanced.csv examples/expected_outputs/tiers.csv examples/expected_outputs/stock.csv examples/expected_outputs/
COPY docs/media/sales-recording.mp4 docs/media/formula-recording.mp4 docs/media/excel-recording.mp4 docs/media/complex-recording.mp4 docs/media/advanced-recording.mp4 docs/media/tiers-recording.mp4 docs/media/stock-recording.mp4 docs/media/unsheet-tour.mp4 docs/media/
RUN install -d -o 10001 -g 10001 -m 700 /var/lib/unsheet && python -B -m unsheet.beta --help >/dev/null
USER 10001:10001
ENTRYPOINT ["python", "-m", "unsheet.beta", "--container", "--config", "/run/unsheet", "--data-dir", "/var/lib/unsheet"]
