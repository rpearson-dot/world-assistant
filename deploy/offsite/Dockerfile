# Off-site backup (docker-compose.offsite.yml): restic (encrypted, versioned snapshots) through rclone (OneDrive, and a
# PC's shared folder over SMB). Run by the updater (scripts/offsite-run.sh), never left running.
FROM alpine:3.23
RUN apk add --no-cache bash coreutils restic rclone ca-certificates tzdata
COPY offsite.sh /usr/local/bin/offsite.sh
USER 10001:10001
ENTRYPOINT ["bash", "/usr/local/bin/offsite.sh"]
