# brain web in server mode (brainDev README, server section). The image holds only Python, git, rclone and the web packages;
# the code runs from the bind-mounted brain (/brain/.brain), so `brain update` on the host updates the app too
# (restart the container after an update; rebuild only when requirements.txt changes).
# Built by compose.yaml (same folder); by hand from the brain folder:
#   docker build -t brainweb -f .brain/web/docker/Dockerfile .brain/web
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends git openssh-client rclone ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BRAIN_WEB_PYTHON=/usr/local/bin/python \
    XDG_STATE_HOME=/state HOME=/root
EXPOSE 7373
CMD ["python", "/brain/.brain/web/serve.py", "--brain", "/brain", "--server", "--host", "0.0.0.0", "--port", "7373"]
