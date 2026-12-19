FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY psc_pipeline.py .
COPY data/*.txt.gz data/
USER 10001:10001
ENTRYPOINT ["python", "-Bu", "-m", "psc_pipeline"]
