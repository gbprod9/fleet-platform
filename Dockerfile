FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 FLEET_DATA_DIR=/data FLEET_ENV=production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -r -u 10001 fleet && mkdir /data && chown fleet /data
USER fleet
VOLUME /data
EXPOSE 8000
# Un seul processus, plusieurs fils (la limite de tentatives par IP est en base, voir README).
CMD ["gunicorn", "-w", "1", "--threads", "4", "--timeout", "120", "-b", "0.0.0.0:8000", "wsgi:app"]
