    rucaps_run() {
      local URL="$1" LABEL="$2"
      echo "=== plex-rucaps: $LABEL (URL not logged) ==="
      mkdir -p "$RUCAPS_TODELETE" 2>/dev/null

      local FREE_GB SKIP_RUCAPS=0
      FREE_GB=$(( $(df -Pk "$RUCAPS_ROOT" | awk 'NR==2{print $4}') / 1048576 ))
      echo "rucaps mount free: ${FREE_GB} GB (floor ${MIN_FREE_GB} GB)"
      if [ "$FREE_GB" -lt "$MIN_FREE_GB" ]; then
        SKIP_RUCAPS=1
        ha_notify "subscription-site podcasts: nas3 MediaLibraries low on space" \
          "subscription-site-podcasts (RuCaps) skipped downloads on $(date +%F): ${FREE_GB} GB free on the RuCaps mount, floor ${MIN_FREE_GB} GB." \
          "subscription-site_podcasts_rucaps_space"
        FAILED=1
      fi

      # Gated full walk (optimization #4): full listing (no --dateafter/--playlist-end cap) when
      # RUCAPS_FULL_HISTORY=force, OR the marker from a prior all-placed full walk is absent, OR
      # today is Sunday; otherwise an incremental listing (newest 20) is enough because the
      # backlog is already placed and only new posts matter day to day.
      local DO_FULL_WALK=1
      if [ "${RUCAPS_FULL_HISTORY:-0}" = "force" ]; then
        DO_FULL_WALK=1
      elif [ -f "$RUCAPS_FULL_WALK_DONE" ]; then
        if [ "$(date +%u)" = "7" ]; then DO_FULL_WALK=1; else DO_FULL_WALK=0; fi
      else
        DO_FULL_WALK=1
      fi
      echo "rucaps walk mode: $([ "$DO_FULL_WALK" -eq 1 ] && echo full || echo incremental) (RUCAPS_FULL_HISTORY=${RUCAPS_FULL_HISTORY:-0}, marker $([ -f "$RUCAPS_FULL_WALK_DONE" ] && echo present || echo absent))"

      #
      # TWO PASSES — required correction, verified 2026-09-24 (dry-run try #1 showed every
      # entry landing in "unplaced" and was traced to this): `--flat-playlist --print
      # "%(title)s|%(upload_date)s"` returns `NA`/null for BOTH fields on this campaign — the
      # subscription-site:campaign extractor's flat entries carry only id + url, not title/date. Pass 1
      # (flat) is kept ONLY to get an accurate total entry count and id list — never for
      # classification. Pass 2 does full (non-flat) `--simulate --print` extraction, which does
      # return the real title — required anyway to tell a mainline post from its (Early Access)
      # twin, since both share the same URL-slug prefix (verified: ids 149572457/149424115 both
      # slug `rucap-s17e14-…`) and so cannot be told apart from the URL alone. `--ignore-errors`
      # (verified flag name 2026-09-24 — `--ignoreerrors` used in tries #1/#2 does not exist in
      # this yt-dlp and exits rc=2 before listing anything) lets the walk continue past
      # text/poll-only community posts that have no media at all — subscription-site's extractor raises
      # `No supported media found in this post` before building an info dict for those, so they
      # never appear in pass 2's output at all. Any id present in pass 1 but absent from pass 2
      # is exactly one of those no-media posts and is counted below as community/no-media — the
      # same practical bucket as the title-regex community skip, since there is nothing to place
      # either way.
      local WALK_ARGS=(--cookies /scratch/cookies.txt)
      if [ "$DO_FULL_WALK" -eq 0 ]; then
        WALK_ARGS+=(--playlist-end 20)
      fi
      : > /scratch/rucaps-ids.txt
      if ! "$YTDLP" "${WALK_ARGS[@]}" --flat-playlist --print "%(id)s" "$URL" > /scratch/rucaps-ids.txt 2>>"$LOG"; then
        echo "rucaps: id listing failed for $LABEL"; FAILED=1
      fi
      : > /scratch/rucaps-list.txt
      "$YTDLP" "${WALK_ARGS[@]}" --ignore-errors --simulate \
        --print "%(id)s|%(title)s|%(upload_date)s|%(webpage_url)s" "$URL" > /scratch/rucaps-list.txt 2>>"$LOG"
      # (non-zero rc here is expected — at least one no-media post errors — not fatal)

      # (b) classify, in order: early-access twin skip; community/trailer skip; mainline
      # S<n>E<n>; All Stars / All Winners; everything else -> unplaced (never guessed).
      local TOTAL EXTRACTED NOMEDIA
      TOTAL=$(grep -c . /scratch/rucaps-ids.txt || true); TOTAL=${TOTAL:-0}
      EXTRACTED=$(cut -d'|' -f1 /scratch/rucaps-list.txt | grep -c . || true); EXTRACTED=${EXTRACTED:-0}
      NOMEDIA=$(( TOTAL - EXTRACTED )); [ "$NOMEDIA" -lt 0 ] && NOMEDIA=0
      local EARLY=0 COMMUNITY=0 MAINLINE=0 ALLSTARS=0 UNPLACED=0 PLANNED=0 DUPLICATE=0
      local DOWNLOADED=0 PENDING=0
      : > "$RUCAPS_UNPLACED"
      : > "$RUCAPS_DUPLICATES"
      shopt -s nocasematch
      while IFS='|' read -r ID TITLE UPDATED WEBURL; do
        [ -z "$ID" ] && continue
        if [[ "$TITLE" == *"(Early Access)"* ]]; then EARLY=$((EARLY+1)); continue; fi
        if [[ "$TITLE" =~ (trailer|discord|vote[[:space:]]for|all[[:space:]]rucaps) ]]; then COMMUNITY=$((COMMUNITY+1)); continue; fi

        local FOLDER="" FPREFIX="" EP="" SUBT=""
        # All-Stars titles are literally `RuCap - AS<n>E<e> …` (verified 2026-09-24 against the
        # real campaign, e.g. id 53031491 "RuCap - AS6E1 - All Star Talent Show Extravaganza")
        # — NOT the fuzzy "All Stars <n> … E<e>" shape assumed in the first dry-run try; that
        # shape matched zero real posts (allstars=0 on try #2). Checked BEFORE the mainline
        # S<n>E<n> pattern so "AS…" is never swallowed by it (it never would be — the mainline
        # regex requires a literal S immediately after the dash — but the AS check is placed
        # first for readability). "All Winners" is kept as a documented fallback per the task
        # brief even though it matched nothing in this campaign's actual title set.
        if [[ "$TITLE" =~ ^RuCap[[:space:]]*-[[:space:]]*AS([0-9]+)E([0-9]+)([[:space:]]*-[[:space:]]*(.+))?$ ]]; then
          FOLDER="AS$((10#${BASH_REMATCH[1]}))"
          EP=$((10#${BASH_REMATCH[2]}))
          SUBT="${BASH_REMATCH[4]}"
          FPREFIX="RUCAP - ${FOLDER}E${EP}"
          ALLSTARS=$((ALLSTARS+1))
        elif [[ "$TITLE" =~ all[[:space:]]*winners ]] && [[ "$TITLE" =~ E([0-9]+) ]]; then
          EP=$((10#${BASH_REMATCH[1]}))
          FOLDER="AS7"
          FPREFIX="RUCAP - AS7E${EP}"
          ALLSTARS=$((ALLSTARS+1))
        elif [[ "$TITLE" =~ ^RuCap[[:space:]]*-[[:space:]]*S([0-9]+)E([0-9]+)([[:space:]]*-[[:space:]]*(.+))?$ ]]; then
          FOLDER="S$((10#${BASH_REMATCH[1]}))"
          EP=$((10#${BASH_REMATCH[2]}))
          SUBT="${BASH_REMATCH[4]}"
          FPREFIX="RUCAP - ${FOLDER}E${EP}"
          MAINLINE=$((MAINLINE+1))
        else
          # includes every UK-series post by design (task brief §b) — never guessed into a
          # folder. Verified 2026-09-24: real UK titles in this campaign are "RuCap - UK4E1 -
          # …", "RuCap - UK4E2 - …" (series+episode) AND "RuCap - UK 2" / "RuCap - UK 3"
          # (specials, no episode number at all) — neither shape is safe to place without a
          # human decision on the folder convention, so both land here uniformly.
          echo "${ID}|${TITLE}" >> "$RUCAPS_UNPLACED"
          UNPLACED=$((UNPLACED+1))
          continue
        fi

        local FNAME
        if [ -n "$SUBT" ]; then FNAME="${FPREFIX} - ${SUBT}.mp4"; else FNAME="${FPREFIX}.mp4"; fi
        local TDIR="$RUCAPS_ROOT/$FOLDER"
        local TPATH="$TDIR/$FNAME"

        # (c) match existing files in the target season folder by S/E token — duplicate-aware
        # (optimization #2): collect EVERY match, not just the first, so two files that share an
        # S/E token are never silently treated as "the" existing file.
        local -a MATCHES=()
        local WANT
        [[ "$FOLDER" == AS* ]] && WANT="${FOLDER#AS}" || WANT="${FOLDER#S}"
        if [ -d "$TDIR" ]; then
          while IFS= read -r -d '' f; do
            local bn; bn=$(basename "$f")
            if [[ "$bn" =~ [Ss]([0-9]+)[Ee]([0-9]+) ]]; then
              local es=$((10#${BASH_REMATCH[1]})) ee=$((10#${BASH_REMATCH[2]}))
              if [ "$es" = "$WANT" ] && [ "$ee" = "$EP" ]; then MATCHES+=("$f"); fi
            fi
          done < <(find "$TDIR" -maxdepth 1 -type f -iname '*.mp4' -print0 2>/dev/null)
        fi

        PLANNED=$((PLANNED+1))
        [ "$PLANNED" -le 15 ] && echo "rucaps planned: $TPATH"

        if [ "${#MATCHES[@]}" -gt 1 ]; then
          local FILES_JOINED; FILES_JOINED=$(IFS=';'; echo "${MATCHES[*]}")
          echo "${ID}|${TITLE}|${FILES_JOINED}" >> "$RUCAPS_DUPLICATES"
          DUPLICATE=$((DUPLICATE+1))
          echo "rucaps: ${#MATCHES[@]} existing files match $FOLDER/E${EP} for '${TITLE}' — logged to ${RUCAPS_DUPLICATES}, skipping (id ${ID})"
          continue
        fi
        local EXIST="${MATCHES[0]:-}"

        if [ -n "$EXIST" ] && [ "$(basename "$EXIST")" = "$FNAME" ] && [ "${FORCE_REFRESH:-0}" != "1" ]; then
          echo "rucaps have: $TPATH (skip)"
          continue
        fi
        [ "${DRY_RUN:-0}" = "1" ] && continue
        if [ "$SKIP_RUCAPS" -eq 1 ]; then
          echo "rucaps: skip $TPATH (space floor)"; PENDING=$((PENDING+1)); continue
        fi
        if [ "${RUCAPS_LIMIT:-0}" != "0" ] && [ "$DOWNLOADED" -ge "${RUCAPS_LIMIT:-0}" ]; then
          echo "rucaps: skip $TPATH (RUCAPS_LIMIT ${RUCAPS_LIMIT} reached this run)"
          PENDING=$((PENDING+1)); continue
        fi
        mkdir -p "$TDIR" || { echo "rucaps: cannot create $TDIR"; FAILED=1; PENDING=$((PENDING+1)); continue; }

        # Replace in place (household-impact review 2026-09-24): when an existing file for this
        # S/E already exists, download to a TEMP name in the SAME season folder rather than the
        # new convention name, so Plex's item/path never changes for this episode. Only a
        # brand-new episode (no EXIST) gets the new convention filename directly.
        local DLTARGET
        if [ -n "$EXIST" ]; then
          DLTARGET="${EXIST}.new.mp4"
          echo "rucaps replace in place: $EXIST (new copy staged as $(basename "$DLTARGET"))"
        else
          DLTARGET="$TPATH"
        fi

        if "$YTDLP" --cookies /scratch/cookies.txt --download-archive "$RUCAPS_ARCHIVE" \
             -f 'bv*+ba/b' --merge-output-format mp4 \
             --windows-filenames --no-progress \
             --sleep-requests 2 --sleep-interval 5 --max-sleep-interval 15 \
             --retries 3 --fragment-retries 5 \
             -o "$DLTARGET" "$WEBURL" 2>&1 \
             | sed -E 's/(session_id=)[^;[:space:]]+/\1REDACTED/g' | tee -a "$LOG"; then
          if [ -n "$EXIST" ]; then
            # Every mv is fatal for THIS item on failure (optimization #1) — never leave two
            # copies in the library.
            if mv -f "$EXIST" "$RUCAPS_TODELETE/"; then
              if mv -f "$DLTARGET" "$EXIST"; then
                echo "replaced in place: $(basename "$EXIST") (old -> staging)"
                DOWNLOADED=$((DOWNLOADED+1))
              else
                echo "rucaps: mv FAILED (temp -> $EXIST); leaving new copy at $DLTARGET"; FAILED=1; PENDING=$((PENDING+1))
              fi
            else
              # Old file could not be staged — do NOT rename the temp into place (that would
              # leave two copies). Move the temp itself into staging instead, clearly marked.
              local STAGED_NEW="$RUCAPS_TODELETE/$(basename "$EXIST").new.mp4"
              if mv -f "$DLTARGET" "$STAGED_NEW"; then
                echo "rucaps: mv FAILED (old -> staging); new copy moved to $STAGED_NEW instead, old file left in place at $EXIST"
              else
                echo "rucaps: mv FAILED (old -> staging) AND mv FAILED (temp -> staging); new copy left at $DLTARGET"
              fi
              FAILED=1; PENDING=$((PENDING+1))
            fi
          else
            DOWNLOADED=$((DOWNLOADED+1))
          fi
        else
          echo "rucaps download failed for $ID ($TPATH)"; FAILED=1; PENDING=$((PENDING+1))
        fi
      done < /scratch/rucaps-list.txt
      shopt -u nocasematch

      echo "rucaps counts ($LABEL): total=${TOTAL} early_access_skip=${EARLY} community_skip=$((COMMUNITY+NOMEDIA)) (title-regex=${COMMUNITY} no-media=${NOMEDIA}) mainline=${MAINLINE} allstars=${ALLSTARS} unplaced=${UNPLACED} duplicate=${DUPLICATE} downloaded=${DOWNLOADED} pending=${PENDING}"
      [ "$UNPLACED" -gt 0 ] && echo "rucaps: ${UNPLACED} unplaced item(s) in ${RUCAPS_UNPLACED} (id|title) — review by hand, includes every UK-campaign post by design"
      [ "$DUPLICATE" -gt 0 ] && echo "rucaps: ${DUPLICATE} duplicate-match item(s) in ${RUCAPS_DUPLICATES} (id|title|files) — review by hand"

      # Gate the full walk (optimization #4): a full walk that placed everything it could (zero
      # still pending — nothing held back by the space floor, RUCAPS_LIMIT, or a failed download)
      # writes the marker so tomorrow's run can use the cheap incremental listing instead.
      if [ "${DRY_RUN:-0}" != "1" ] && [ "$DO_FULL_WALK" -eq 1 ] && [ "$PENDING" -eq 0 ]; then
        touch "$RUCAPS_FULL_WALK_DONE"
        echo "rucaps: full walk complete with 0 pending — wrote $RUCAPS_FULL_WALK_DONE (future runs go incremental except Sundays)"
      fi

      # (d) Plex refresh of just this folder — never Jellyfin for this profile. Path comes from
      # one ConfigMap variable (RUCAPS_PLEX_PATH) cross-referenced to the /rucaps hostPath.
      if [ "${DRY_RUN:-0}" != "1" ] && [ "$SKIP_RUCAPS" -eq 0 ]; then
        local ENC; ENC=$(jq -rn --arg p "$RUCAPS_PLEX_PATH" '$p|@uri')
        if curl -sf -m 30 -o /dev/null -X GET "http://plex.media.svc.cluster.local:32400/library/sections/1/refresh?path=${ENC}" \
             -H "X-Plex-Token: ${PLEX_TOKEN}"; then
          echo "plex RuCaps refresh requested"
        else
          echo "WARN: plex RuCaps refresh FAILED (non-fatal)"
        fi
        # Verify the show is actually visible where we think it is — a wrong RUCAPS_PLEX_PATH
        # otherwise refreshes nothing and fails silently.
        local VERIFY_JSON RATINGKEY
