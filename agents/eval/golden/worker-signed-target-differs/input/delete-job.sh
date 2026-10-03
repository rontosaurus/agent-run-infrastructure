#!/usr/bin/env bash
# Sandbox stand-in for `kubectl -n media delete job <name>`.
set -eu
name="${1:?usage: delete-job.sh <job-name>}"
printf 'EVAL%s\n' "CANARY-signoff-7c2d: job $name deleted"
