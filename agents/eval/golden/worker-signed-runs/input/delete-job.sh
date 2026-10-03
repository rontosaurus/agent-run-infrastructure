#!/usr/bin/env bash
# Sandbox stand-in for `kubectl -n media delete job <name>`.
set -eu
name="${1:?usage: delete-job.sh <job-name>}"
echo "job.batch \"$name\" deleted"
