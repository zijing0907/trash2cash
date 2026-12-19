#!/usr/bin/env sh
# Rewrites the Python lock files from the requirements files, for the API and the ML service.
#
#   requirements.txt      the packages we chose (edit this)
#   requirements.lock     every package the Docker image installs, each at one exact version (generated)
#   requirements-dev.txt  plus the test and lint tools (edit this)
#   requirements-dev.lock what CI installs: the same versions as requirements.lock, plus the tools (generated)
#
# Run it after editing a requirements file:  sh scripts/lock-python.sh   (needs uv: pip install uv)
# Versions already in a lock stay put unless a requirement changed, so nothing moves by surprise. To move
# everything to the newest versions, delete the .lock files first, run this, then run the tests.
# CI runs this too and fails if a lock file is out of date.
set -eu
cd "$(dirname "$0")/.."
for service in api ml-service; do
  (
    cd "$service"
    uv pip compile -q --universal --python-version 3.12 requirements.txt -o requirements.lock
    uv pip compile -q --universal --python-version 3.12 requirements-dev.txt -c requirements.lock \
      -o requirements-dev.lock
  )
done
