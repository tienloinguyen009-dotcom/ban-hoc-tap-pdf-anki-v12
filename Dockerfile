FROM python:3.12-slim
# antiword: đọc .doc · tesseract: OCR PDF scan và ảnh (6 ngôn ngữ)
RUN apt-get update && apt-get install -y --no-install-recommends antiword tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra tesseract-ocr-deu tesseract-ocr-ita tesseract-ocr-jpn tesseract-ocr-chi-sim && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
