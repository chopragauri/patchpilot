FROM python:3.12-slim

RUN pip install --no-cache-dir pytest==9.2.0 \
    && useradd --create-home --uid 1000 sandbox

COPY entrypoint.py policy.py diffutil.py /opt/patchpilot/

USER sandbox
WORKDIR /work
ENTRYPOINT ["python", "/opt/patchpilot/entrypoint.py"]
