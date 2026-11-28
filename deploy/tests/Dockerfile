# syntax=docker/dockerfile:1
#
# The test runner (docker-compose.tests.yml). It holds the locked dev dependencies and the tools the test suite
# and the repo's scripts use; the source is mounted in at run time, so there is nothing to rebuild after an edit.
# It carries no secret and no application data.
ARG BASE_IMAGE=python:3.14-slim
FROM ${BASE_IMAGE}
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# postgresql-client  psql/pg_isready: wait for the test database and inspect it
# samba              a real SMB server, so tests/test_ha_smb.py runs (the same share CI sets up)
# shellcheck         the scripts carry shellcheck directives; lets them be linted here too
# git, bash, curl    the script tests and a shell to work in
# nodejs, npm        the services/supermarket tests (npm ci --ignore-scripts, then npm test)
RUN apt-get update -q \
 && apt-get install -y -q --no-install-recommends postgresql-client samba shellcheck git bash curl ca-certificates nodejs npm \
 && rm -rf /var/lib/apt/lists/*

# The same unprivileged uid owns the share and runs the tests, so what Samba writes the tests can read.
RUN useradd -u 10001 -M -s /bin/bash hauser \
 && mkdir -p /srv/haconfig /var/lib/smbtest/lock /var/lib/smbtest/private /var/lib/smbtest/state /var/lib/smbtest/cache \
             /var/lib/smbtest/pid /var/lib/smbtest/ncalrpc \
 && chown hauser /srv/haconfig

COPY requirements.lock requirements-dev.lock /tmp/
RUN pip install --require-hashes --no-deps -r /tmp/requirements.lock -r /tmp/requirements-dev.lock

COPY deploy/tests/smb-test.conf /etc/samba/smb-test.conf
COPY deploy/tests/smb-start.sh /usr/local/bin/smb-start
COPY deploy/tests/run-in-container.sh /usr/local/bin/wa-run-tests
RUN chmod 0755 /usr/local/bin/smb-start /usr/local/bin/wa-run-tests

WORKDIR /src
USER hauser
# An entrypoint, not a CMD: arguments given to `compose run` (test paths) are passed to the script, not run as programs.
ENTRYPOINT ["wa-run-tests"]
