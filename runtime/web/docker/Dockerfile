# brain web in server mode (brainDev README, server section). The image holds only Python, git and rclone (the web
# server is standard library since 0.10.0); the code runs from the bind-mounted brain (/brain/.brain), so
# `brain update` on the host updates the app too (it sees the new code and starts itself again).
# Built by compose.yaml (same folder); by hand from the brain folder:
#   docker build -t brainweb -f .brain/web/docker/Dockerfile .brain/web
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends git openssh-client rclone ca-certificates \
 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 XDG_STATE_HOME=/state HOME=/root
EXPOSE 7373
CMD ["python", "-I", "/brain/.brain/web/serve.py", "--brain", "/brain", "--server", "--host", "0.0.0.0", "--port", "7373"]
