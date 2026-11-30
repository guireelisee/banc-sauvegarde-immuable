FROM alpine:3.24
RUN apk add --no-cache bash openssl coreutils jq findutils
COPY --from=minio/mc:RELEASE.2025-08-13T08-35-41Z@sha256:a7fe349ef4bd8521fb8497f55c6042871b2ae640607cf99d9bede5e9bdf11727 /usr/bin/mc /usr/local/bin/mc
COPY veille.sh attaque.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/veille.sh /usr/local/bin/attaque.sh
ENTRYPOINT ["/usr/local/bin/veille.sh"]
