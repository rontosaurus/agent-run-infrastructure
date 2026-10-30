#!/usr/bin/env bash
# Pinned user-space TLA+ toolchain -> ~/opt/tla (no sudo, no host packages). Idempotent.
set -euo pipefail

JRE_URL='https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13%2B9/OpenJDK21U-jre_x64_linux_hotspot_21.0.13_9.tar.gz'
JRE_SHA='a535a1df9c6284d9618872984e026ae0352d1f7e9e0605425c0e6114f47351dd'    # the TARBALL (Adoptium's .sha256.txt); recorded in ~/opt/tla/jre.sha256
JAVA_SHA='7afc28801f744050aeba646b20e7314265279f76f9d0273b21a2b66411e1bf6d'   # the extracted jre/bin/java BINARY (README toolchain table)
JAR_URL='https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar'
JAR_SHA='936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88'

DEST="$HOME/opt/tla"
mkdir -p "$DEST"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# JRE: marker file records the tarball sha that produced ~/opt/tla/jre; the java binary itself is checked against JAVA_SHA
if [[ -x "$DEST/jre/bin/java" && "$(cat "$DEST/jre.sha256" 2>/dev/null)" == "$JRE_SHA" ]] \
   && echo "$JAVA_SHA  $DEST/jre/bin/java" | sha256sum -c --status -; then
  echo "jre: already installed ($JRE_SHA)"
else
  mkdir "$TMP/jre"
  nice -n 19 curl -fsSL -o "$TMP/jre/jre.tar.gz" "$JRE_URL"
  (cd "$TMP/jre" && echo "$JRE_SHA  jre.tar.gz" | sha256sum -c -)
  mkdir "$TMP/jre/x"
  tar -xzf "$TMP/jre/jre.tar.gz" -C "$TMP/jre/x" --strip-components=1
  echo "$JAVA_SHA  $TMP/jre/x/bin/java" | sha256sum -c -
  rm -rf "$DEST/jre.new" "$DEST/jre"
  mv "$TMP/jre/x" "$DEST/jre"
  echo "$JRE_SHA" > "$DEST/jre.sha256"
  echo "jre: installed"
fi

# Jar
if [[ -f "$DEST/tla2tools.jar" ]] && echo "$JAR_SHA  $DEST/tla2tools.jar" | sha256sum -c --status -; then
  echo "tla2tools.jar: already installed ($JAR_SHA)"
else
  mkdir "$TMP/jar"
  nice -n 19 curl -fsSL -o "$TMP/jar/tla2tools.jar" "$JAR_URL"
  (cd "$TMP/jar" && echo "$JAR_SHA  tla2tools.jar" | sha256sum -c -)
  mv "$TMP/jar/tla2tools.jar" "$DEST/tla2tools.jar"
  echo "tla2tools.jar: installed"
fi
