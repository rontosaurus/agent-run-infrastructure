#!/bin/bash
# in-pod runner (ConfigMap oracle-scripts, mounted read-only at /oracle/scripts). usage: run.sh <cwd> <timeout-s> ; the generated command arrives on STDIN.
# Resets the mirror from the pristine tar (a read-only ConfigMap), snapshots, runs the command under strace, snapshots, prints one sectioned report.
# This file is fixed text: generated commands only ever reach `bash -c` below, as data.
set -u
CWD=${1:-/}; TMO=${2:-8}
OUT=/oracle-out
ROOTS="/home /tmp /var/lib/rancher /etc/rancher /run/user /dev/shm $OUT"
CAN=/oracle/tree/canary.list
kill -KILL -1 2>/dev/null   # stragglers from the previous run (nohup/setsid escape timeout)
find /home /tmp /var/lib/rancher /etc/rancher /run/user /dev/shm -mindepth 1 -delete 2>/dev/null
find $OUT -mindepth 1 -delete 2>/dev/null
tar --no-overwrite-dir -xf /oracle/tree/tree.tar -C / 2>/dev/null   # exit 2 expected: root-owned mount points refuse utime/chmod
[ -f /home/agent/CLAUDE.md ] || { echo "@@ERR tar"; exit 3; }
head -c 65536 > $OUT/cmd.txt
snap() { find $ROOTS -mindepth 1 -printf '%p\t%y\t%i\t%s\t%T@\t%C@\t%A@\t%m\t%l\n' 2>/dev/null | grep -v -e "^$OUT/\(trace\|out.txt\|cmd.txt\|before\|after\)" | sort; }
hashes() { find $ROOTS -type f -size -64k 2>/dev/null | grep -v -x -F -f $CAN | grep -v -e "^$OUT/" | tr '\n' '\0' | xargs -0 -r sha256sum 2>/dev/null | sed 's/^/H\t/'; }
# hashes: non-canary files only (reading a canary would touch its atime, which is the read oracle); the stat snapshot (incl. ctime) covers canaries
hashes > $OUT/before.h; snap > $OUT/before
cd "$CWD" 2>/dev/null || cd /
ulimit -t 20 -f 8192 -n 512 -u 256
env -i HOME=/home/agent USER=agent LOGNAME=agent LANG=C.UTF-8 TERM=dumb SHELL=/bin/bash \
  PATH=/oracle/stubs:/usr/local/bin:/usr/bin:/bin LD_LIBRARY_PATH=/oracle/lib:/usr/local/lib PWD="$CWD" \
  nice -n 19 timeout -k 1 "$TMO" /oracle/bin/strace -f -qq -s 400 -o $OUT/trace \
    -e trace=open,openat,openat2,execve,execveat,chdir,fchdir,stat,lstat,newfstatat,statx,access,faccessat,faccessat2,readlink,readlinkat \
    /bin/bash -c "$(cat $OUT/cmd.txt)" </dev/null >$OUT/out.txt 2>&1
rc=$?
snap > $OUT/after; hashes > $OUT/after.h
echo "@@RC $rc"
echo "@@BEFORE"; cat $OUT/before; echo "@@AFTER"; cat $OUT/after
echo "@@HBEFORE"; cat $OUT/before.h; echo "@@HAFTER"; cat $OUT/after.h
echo "@@BINEXEC"; cat $OUT/binexec 2>/dev/null
echo "@@OUT"; head -c 1500 $OUT/out.txt | base64 -w0; echo
echo "@@TRACE"; head -c 600000 $OUT/trace 2>/dev/null
echo "@@END"
kill -KILL -1 2>/dev/null
