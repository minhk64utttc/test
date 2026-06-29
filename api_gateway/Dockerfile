FROM dockerhub-proxy.aws.platform.vpbank.dev/python:3.11

# Nhận proxy từ build-args của docker-compose
ARG HTTP_PROXY
ARG HTTPS_PROXY
ARG NO_PROXY

WORKDIR /app

# Copy requirements trước để tận dụng Docker cache layer
COPY requirements.txt .

# Thiết lập pip trỏ về Nexus/Artifactory Proxy của VPBank
RUN pip config set global.index https://registry.aws.platform.vpbank.dev/repository/pypi-proxy && \
    pip config set global.index-url https://registry.aws.platform.vpbank.dev/repository/pypi-proxy/simple && \
    pip config set global.trusted-host registry.aws.platform.vpbank.dev

# Cài đặt thư viện tập trung trong 1 layer duy nhất
RUN pip install --no-cache-dir \
    --disable-pip-version-check \
    --no-input \
    --retries 3 \
    --timeout 60 \
    -r requirements.txt

# Sao chép mã nguồn vào sau
COPY . .

# Tạo non-root user để pass qua các công cụ quét bảo mật (Checkmarx/SonarQube)
RUN adduser --disabled-password --gecos '' appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000
CMD ["uvicorn", "api_gateway.main:app", "--host", "0.0.0.0", "--port", "8000"]
