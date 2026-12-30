# The docs assistant. Build from the repository root:
#   docker build -f rag/Dockerfile -t masar-rag .
FROM python:3.12-slim

WORKDIR /app
COPY rag/requirements.txt rag/requirements.txt
RUN pip install --no-cache-dir -r rag/requirements.txt

# The whole repository is the corpus; the service only reads it.
COPY . .

EXPOSE 8070
CMD ["uvicorn", "rag.app:app", "--host", "0.0.0.0", "--port", "8070"]
