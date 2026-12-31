#!/usr/bin/env bash
# CI: the images built beside the app are built and used, not only linted.
#
#   the updater          its docker and compose commands, as the update scripts use them, against this machine's Docker
#                        and older servers (a NAS's Docker is often behind), and the tools the scripts call
#   the off-site backup  offsite.sh for real, to a folder (the OneDrive path) and an SMB share (the PC path): a
#                        repository started by the image as it was on main is carried on by this one, and what comes
#                        back is what went in
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"; NET=wa-side; SERVERS="${WA_SIDE_SERVERS:-27 25}"
step() { printf '\n== %s\n' "$*"; echo "::notice title=side images::$*"; }
fail() { echo "::error::$*"; exit 1; }
clean() { docker rm -fv wa-side-smb $(for v in $SERVERS; do echo "wa-side-dind-$v"; done) >/dev/null 2>&1 || true
  docker network rm $NET >/dev/null 2>&1 || true; sudo rm -rf "$WORK" 2>/dev/null || rm -rf "$WORK"; }
trap clean EXIT
docker network create $NET >/dev/null

step "the updater image builds and has the scripts' tools"
docker build -q -t wa-updater:ci deploy/updater >/dev/null
docker run --rm wa-updater:ci bash -c 'for t in bash curl git flock python3 sed grep find date timeout docker; do command -v $t >/dev/null || { echo "no $t"; exit 1; }; done; docker --version; docker compose version'

mkdir -p "$WORK/p" "$WORK/cfg"; echo '{}' > "$WORK/cfg/config.json"
ro=(-e DOCKER_CONFIG=/cfg -e BUILDX_CONFIG=/tmp/buildx -v "$WORK/cfg:/cfg:ro")  # as docker-compose.yml runs the updater
cat > "$WORK/p/docker-compose.yml" <<'Y'
services:
  a:
    image: alpine:3.22
    command: ["sleep", "600"]
    healthcheck: {test: ["CMD", "true"], interval: 1s}
  b:
    build: .
    image: side-b:local
    command: ["sleep", "600"]
    depends_on: {a: {condition: service_healthy}}
Y
printf 'FROM alpine:3.22\nRUN echo hi > /hi\n' > "$WORK/p/Dockerfile"
# What scripts/{deploy,rollout,auto-deploy}.sh and module-runner.py ask of Docker
cat > "$WORK/p/drive.sh" <<'S'
set -euo pipefail
cd /p
docker version --format 'client {{.Client.Version}}, server {{.Server.Version}}, API {{.Client.APIVersion}}'
docker compose pull --ignore-buildable --quiet
docker compose build --pull -q
docker compose up -d --quiet-pull
[ -n "$(docker compose ps --status running -q a)" ]
[ "$(docker compose ps --format '{{.Health}}' a)" = healthy ]
[ "$(docker compose exec -T b cat /hi)" = hi ]
[ "$(docker compose run --rm --no-deps -T b echo ran | tail -1)" = ran ]
docker compose config --services | grep -qx b
docker compose config --images | grep -qx side-b:local
docker compose up -d --no-deps --scale b=2 --no-recreate b
[ "$(docker compose ps -q b | wc -l)" = 2 ]
docker images --digests --format '{{.Repository}} {{.Digest}}' | grep -q '^alpine sha256:'
docker image inspect --format '{{.Id}}' side-b:local | grep -q '^sha256:'
docker image inspect --format '{{index .RepoDigests 0}}' alpine:3.22 | grep -q '@sha256:'
id="$(docker compose ps -q a)"; docker inspect --format '{{.State.Status}}' "$id" | grep -qx running
docker compose logs --tail 5 >/dev/null
docker compose restart a >/dev/null
docker compose down -v --remove-orphans >/dev/null
docker rmi side-b:local >/dev/null
echo "every command worked"
S
step "the updater drives this machine's Docker"
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$WORK/p:/p" "${ro[@]}" wa-updater:ci bash /p/drive.sh
for v in $SERVERS; do
  step "the updater drives a Docker $v server"
  docker run -d --privileged --name "wa-side-dind-$v" --network $NET -e DOCKER_TLS_CERTDIR= "docker:$v-dind" >/dev/null
  for _ in $(seq 1 40); do docker exec "wa-side-dind-$v" docker info >/dev/null 2>&1 && break; sleep 2; done
  docker run --rm --network $NET -e "DOCKER_HOST=tcp://wa-side-dind-$v:2375" -v "$WORK/p:/p" "${ro[@]}" wa-updater:ci bash /p/drive.sh \
    || { docker logs --tail 30 "wa-side-dind-$v"; fail "the updater image cannot drive Docker $v"; }
done

step "the off-site backup image builds, and the one it replaces"
docker build -q -t wa-offsite:ci deploy/offsite >/dev/null
mkdir -p "$WORK/old"; cp deploy/offsite/offsite.sh "$WORK/old/"
if git show origin/main:deploy/offsite/Dockerfile > "$WORK/old/Dockerfile" 2>/dev/null; then :; else cp deploy/offsite/Dockerfile "$WORK/old/"; fi
docker build -q -t wa-offsite:old "$WORK/old" >/dev/null
for t in old ci; do echo "$t: $(docker run --rm --entrypoint sh "wa-offsite:$t" -c 'restic version; rclone version | head -1' | tr '\n' ' ')"; done

mkdir -p "$WORK"/{src/world-assistant,src/archive,config,cache,status,secrets,repo,out,in}
head -c 3000000 /dev/urandom > "$WORK/in/data.bin"; echo "a letter" > "$WORK/src/archive/letter.txt"
tar -C "$WORK/in" -czf "$WORK/src/world-assistant/wa-1.tar.gz" data.bin
echo "a long test password" > "$WORK/secrets/offsite_restic_password"; echo "share-password" > "$WORK/secrets/offsite_pc_password"
printf '[onedrive]\ntype = alias\nremote = /repo\n' > "$WORK/config/rclone.conf"
sudo chown -R 10001:10001 "$WORK"/{src,config,cache,status,secrets,repo,out}
offsite() {  # image, then docker's own arguments up to --, then the script's
  local img="$1"; shift; local extra=(); while [ "$1" != -- ]; do extra+=("$1"); shift; done; shift
  docker run --rm --network $NET --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges:true --read-only --tmpfs /tmp \
    -v "$WORK/src:/src:ro" -v "$WORK/config:/config" -v "$WORK/cache:/cache" -v "$WORK/status:/status" \
    -v "$WORK/secrets:/run/secrets:ro" -v "$WORK/repo:/repo" -v "$WORK/out:/out" "${extra[@]}" "$img" "$@"
}
good() { sudo cat "$WORK/status/$1.json" | tee /dev/stderr | grep -q '"ok":true' || fail "the $1 run did not succeed"; }
same() {  # what a restore brings back is what was backed up
  sudo rm -rf "$WORK/out"; mkdir "$WORK/out"; sudo chown 10001:10001 "$WORK/out"
  offsite wa-offsite:ci --entrypoint sh "$@" -- -c 'export RESTIC_PASSWORD_FILE=/run/secrets/offsite_restic_password RESTIC_CACHE_DIR=/cache RCLONE_CONFIG=/config/rclone.conf
    [ -z "${PCPW:-}" ] || export RCLONE_CONFIG_PC_PASS="$(rclone obscure "$PCPW")"
    restic -r "$REPO" dump --path /world-assistant.tar latest /world-assistant.tar | tar -xf - -C /out
    restic -r "$REPO" dump --path /src/archive latest /src/archive/letter.txt > /out/letter.txt
    restic -r "$REPO" check --read-data -q'
  sudo cmp "$WORK/in/data.bin" "$WORK/out/data.bin" || fail "the restored backup differs"
  sudo grep -qx "a letter" "$WORK/out/letter.txt" || fail "the restored archive differs"
}

step "a repository made by the old image is carried on by the new one, pruned, checked and restored (the OneDrive path)"
offsite wa-offsite:old -- onedrive; good onedrive
head -c 1000000 /dev/urandom | sudo tee -a "$WORK/in/data.bin" >/dev/null; sleep 1
sudo tar -C "$WORK/in" -czf "$WORK/src/world-assistant/wa-2.tar.gz" data.bin; sudo chown 10001:10001 "$WORK/src/world-assistant/wa-2.tar.gz"
offsite wa-offsite:ci -e OFFSITE_FORGET=1 -e OFFSITE_CHECK=1 -- onedrive; good onedrive
sudo grep -q '"checked":true' "$WORK/status/onedrive.json" || fail "the data was not checked"
sudo grep -q 'wa-2.tar.gz' "$WORK/status/onedrive.files.json" || fail "the newest backup is not listed"
same -e REPO=rclone:onedrive:WorldAssistantBackup

step "and to a shared folder over SMB (the PC path)"
docker run -d --name wa-side-smb --network $NET alpine:3.25 sh -c 'apk add -q --no-cache samba && adduser -D -H backup && mkdir /share && chown backup /share \
  && printf "share-password\nshare-password\n" | smbpasswd -s -a backup \
  && printf "[global]\nserver min protocol = SMB2_10\nmap to guest = never\n[backups]\npath = /share\nread only = no\nvalid users = backup\n" > /etc/samba/smb.conf \
  && exec smbd -F --no-process-group' >/dev/null
for _ in $(seq 1 40); do docker exec wa-side-smb sh -c 'nc -z 127.0.0.1 445' 2>/dev/null && break; sleep 2; done
pc=(-e WA_OFFSITE_PC_HOST=wa-side-smb -e WA_OFFSITE_PC_SHARE=backups -e WA_OFFSITE_PC_USER=backup)
offsite wa-offsite:ci "${pc[@]}" -- pc || { docker logs --tail 20 wa-side-smb; fail "the backup to the share failed"; }
good pc
same -e REPO=rclone:pc:backups/WorldAssistantBackup -e RCLONE_CONFIG_PC_TYPE=smb -e RCLONE_CONFIG_PC_HOST=wa-side-smb \
  -e RCLONE_CONFIG_PC_USER=backup -e PCPW=share-password
echo; echo "side images passed"
