FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/backend
ENV PYTHONPATH=/app/backend
ENV GEMFACET_DATA=/data
ENV GEMFACET_PORT=13700
ENV GEMFACET_FRONTEND=/app/frontend
EXPOSE 13700
CMD ["python", "/app/backend/main.py"]
