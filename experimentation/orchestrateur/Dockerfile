FROM python:3.12-alpine
RUN apk add --no-cache bash
COPY --from=minio/mc:RELEASE.2025-08-13T08-35-41Z@sha256:a7fe349ef4bd8521fb8497f55c6042871b2ae640607cf99d9bede5e9bdf11727 /usr/bin/mc /usr/local/bin/mc
WORKDIR /app
COPY commun.py provisionnement.py mesure.py ./
CMD ["bash", "-c", "python provisionnement.py && python mesure.py"]
