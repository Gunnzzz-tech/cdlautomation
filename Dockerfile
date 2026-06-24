# Container image for running the RE Garrison form-filler on Render (or any
# Docker host). Chromium + chromedriver are installed so Selenium has a real
# browser to drive in headless mode.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    CHROME_BIN=/usr/bin/chromium \
    CHROMEDRIVER_PATH=/usr/bin/chromedriver \
    HEADLESS=true \
    NO_PAUSE=true

# Chromium, its driver, and the shared libs they need.
RUN apt-get update && apt-get install -y --no-install-recommends \
        chromium \
        chromium-driver \
        ca-certificates \
        fonts-liberation \
        libnss3 \
        libxss1 \
        libasound2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Default run: read the sheet and SUBMIT qualified RE Garrison leads, headless.
# Override the command in Render (or `docker run ... <cmd>`) for a dry run.
CMD ["python", "fill_form.py", "--submit"]
