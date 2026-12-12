FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 BIND=0.0.0.0 DATA_DIR=/data
COPY service.py engine.py scenario.json index.html dashboard.js style.css ./
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=4s CMD ["python","-c","from urllib.request import urlopen; urlopen('http://127.0.0.1:8080/health',timeout=2)"]
CMD ["python", "service.py"]
