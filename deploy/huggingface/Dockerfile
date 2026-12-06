# Hugging Face Space (Docker): builds Fine Print from its GitHub repository and serves the buyer's page.
# Rules only: no API key, no model, $0 per run; uploads are read in a temporary folder and deleted after each answer.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/* \
 && useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/venv/bin:$PATH PORT=7860 FINEPRINT_HOSTED=1 FINEPRINT_LOG=/tmp/fineprint_log.jsonl
WORKDIR /home/user/app
ARG REPO=https://github.com/oscarosk/fineprint
ARG REF=main
RUN git clone --depth 1 --branch ${REF} ${REPO} . \
 && python -m venv /home/user/venv \
 && pip install --no-cache-dir -e .
EXPOSE 7860
CMD ["sh", "-c", "fineprint web --host 0.0.0.0 --port ${PORT} --no-browser"]
