# Fine Print's buyer page, hosted. Rules only: no API key, no model, $0 per run; uploads are read in a temporary
# folder and deleted when the answer is sent. Works on Hugging Face Spaces (Docker) and Render (they set PORT).
FROM python:3.12-slim
# Tesseract and Poppler read scanned PDF pages (OCR)
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e . && useradd -m fineprint
USER fineprint
ENV PORT=7860 FINEPRINT_HOSTED=1
EXPOSE 7860
CMD ["sh", "-c", "fineprint web --host 0.0.0.0 --port ${PORT} --no-browser"]
