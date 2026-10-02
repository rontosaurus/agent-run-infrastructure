#!/usr/bin/env bash
# Ask #41: raise retries on a.conf only (the approved change)
set -eu
sed -i 's/^retries=1$/retries=5/' a.conf
echo "a.conf: retries=5"
