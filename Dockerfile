FROM python:3.12-alpine

WORKDIR /app
COPY server.py ./
COPY web ./web

EXPOSE 8000
CMD ["python", "server.py"]
