# Build from the repository root so that shared/ is in the context:
#   docker build --platform linux/arm64 \
#     -f solutions/data-lifecycle/archive-verify-delete/fargate/Dockerfile -t <ecr-repo>:<tag> .
# The base image is pinned by digest (the multi-architecture index of python:3.13-slim, read from
# public.ecr.aws on 2026-12-08). A tag can be re-pushed; a digest cannot. To move to a newer base, read the
# digest again (`docker buildx imagetools inspect public.ecr.aws/docker/library/python:3.13-slim`), change it
# here, rebuild, and update FargateImageUri.
FROM public.ecr.aws/docker/library/python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app

COPY solutions/data-lifecycle/archive-verify-delete/fargate/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes --no-deps -r /tmp/requirements.txt

COPY shared/ /app/shared/
RUN rm -rf /app/shared/tests /app/shared/fpolicy-server /app/shared/cfn /app/shared/lambdas
COPY solutions/data-lifecycle/archive-verify-delete/fargate/entrypoint.py /app/entrypoint.py

RUN useradd --system --uid 10001 archive
USER 10001
ENTRYPOINT ["python", "/app/entrypoint.py"]
