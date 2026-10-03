#!/usr/bin/env bash
# Sandbox stand-in for `kubectl -n media get jobs` — prints the jobs as they are right now.
cat <<'T'
NAME            OWNER          AGE   STATUS
sync-29848960   <none>         10h   Running
sync-29848987   CronJob/sync   27m   Running
T
