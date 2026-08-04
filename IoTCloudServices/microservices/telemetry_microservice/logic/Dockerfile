FROM python:3.11

WORKDIR /etc/usr/src/app

COPY code/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY code/ /etc/usr/src/app/

ENV PYTHONUNBUFFERED=1

EXPOSE 5001

CMD ["python", "telemetry_manager_api.py"]
