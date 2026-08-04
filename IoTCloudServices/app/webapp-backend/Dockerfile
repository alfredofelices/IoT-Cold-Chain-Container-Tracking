FROM python:3.12

COPY ./code /etc/usr/src/app

WORKDIR /etc/usr/src/app

RUN pip install requests Flask Flask-Cors

CMD ["python", "webapp_backend_api.py"]
