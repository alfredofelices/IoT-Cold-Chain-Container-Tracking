FROM python:3.11

WORKDIR /app

COPY code/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY code/ .

ENV PYTHONUNBUFFERED=1

CMD ["python", "message_router.py"]