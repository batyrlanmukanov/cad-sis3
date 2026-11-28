FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir boto3==1.35.76 aws-xray-sdk==2.14.0
COPY app.py .
USER 10001:10001
EXPOSE 8080
CMD ["python", "-u", "app.py"]
