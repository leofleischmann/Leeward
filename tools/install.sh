#!/bin/sh
# Leeward installer for Linux and macOS. Leeward-Setup.exe
# (tools/installer/) does the same on Windows; both follow tools/installer/Core.cs
# and tests/install runs one contract against both.
# Run it from the unpacked package (dist/userchrome):
#
#   sh install.sh [--profile PATH] [--root PATH] [--no-recommended-prefs] [--force]
#   sh install.sh --uninstall [--profile PATH] [--root PATH]
#   sh install.sh --list [--root PATH]
#
# Without --profile it installs into the default profile, and --uninstall
# removes Leeward from every profile that has it. Close Thunderbird first.
# Only files in the profile folder change, and every change is recorded in
# chrome/leeward/state.tsv so that any Leeward uninstaller undoes exactly
# that. Messages in German or English (the locale, or --lang de|en). Exit
# codes: 0 done, 1 error (nothing changed), 2 usage, 3 Thunderbird running,
# 4 Thunderbird version not supported, 5 a newer Leeward installed.
set -eu
# The user's language, before the C locale below (byte-exact awk and sed).
case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in de|de_*|de.*) lang=de ;; *) lang=en ;; esac
LC_ALL=C
export LC_ALL

# L ENGLISH GERMAN: the text in the user's language.
L() { if [ "$lang" = de ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }

here=$(cd "$(dirname "$0")" && pwd)
TAB=$(printf '\t')
FOLDER=chrome/leeward
FORMAT=1
SHEETS="chrome/userChrome.css chrome/userContent.css"

profile=""
root=""
mode=install
recommended=1
force=0
while [ $# -gt 0 ]; do
  case "$1" in
    --profile) [ $# -ge 2 ] || { echo "$(L "missing value for $1" "Wert fehlt für $1")" >&2; exit 2; }; profile=$2; shift 2 ;;
    --root) [ $# -ge 2 ] || { echo "$(L "missing value for $1" "Wert fehlt für $1")" >&2; exit 2; }; root=$2; shift 2 ;;
    --lang) [ $# -ge 2 ] || { echo "$(L "missing value for $1" "Wert fehlt für $1")" >&2; exit 2; }; lang=$2; shift 2 ;;
    --no-recommended-prefs) recommended=0; shift ;;
    --force) force=1; shift ;;
    --uninstall) mode=uninstall; shift ;;
    --list) mode=list; shift ;;
    -h|--help)
      if [ "$lang" = de ]; then
        printf '%s\n' "Leeward installieren, aktualisieren oder entfernen (Thunderbird vorher schließen):" \
          "  sh install.sh [--profile PFAD] [--root PFAD] [--no-recommended-prefs] [--force]" \
          "  sh install.sh --uninstall [--profile PFAD] [--root PFAD]" \
          "  sh install.sh --list [--root PFAD]" \
          "Ohne --profile: das Standardprofil (Entfernen: jedes Profil mit Leeward)." \
          "Rückgabewerte: 0 erledigt, 1 Fehler (nichts geändert), 2 Aufruf, 3 Thunderbird läuft," \
          "4 Thunderbird-Version nicht unterstützt, 5 neuere Leeward-Version installiert."
      else
        sed -n '2,17p' "$0"
      fi
      exit 0 ;;
    *) echo "$(L "unknown option: $1" "unbekannte Option: $1")" >&2; exit 2 ;;
  esac
done

version=$(sed -n 's/^Leeward \([^ ]*\).*/\1/p' "$here/BUILD")

# --- line editing -----------------------------------------------------------
# edit OP FILE prints FILE changed by OP (or answers a question about it).
# Text comes from the environment (LW_TEXT, LW_NAME, LW_EOL), so awk does not
# interpret backslashes. Lines keep their \r in CRLF files, a missing final
# line break stays missing, a BOM stays in front: what Leeward does not
# add or remove stays byte-for-byte as it was (same rules as Core.cs).
AWK_EDIT='
function strip(s) { sub(/\r$/, "", s); return s }
function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
function trim(s) { s = ltrim(s); sub(/[ \t\r]+$/, "", s); return s }
function delline(i,  k) {
  if (i == n && !nl && i > 1) sub(/\r$/, "", L[i - 1])
  for (k = i; k < n; k++) L[k] = L[k + 1]
  delete L[n]; n--
}
function ispref(t, nm, prefix) {
  t = ltrim(strip(t))
  if (prefix) return index(t, "user_pref(\"" nm) == 1
  return index(t, "user_pref(\"" nm "\"") == 1
}
function findpref(nm,  i) { for (i = 1; i <= n; i++) if (ispref(L[i], nm, 0)) return i; return 0 }
function value(t,  p, v) {
  t = ltrim(strip(t)); p = index(t, "\","); if (!p) return ""
  v = trim(substr(t, p + 2)); sub(/;$/, "", v); v = trim(v); sub(/\)$/, "", v); return trim(v)
}
function eolsuffix() { if (haseol) return crlf ? "\r" : ""; return deol == "crlf" ? "\r" : "" }
BEGIN {
  op = ENVIRON["LW_OP"]; n = ENVIRON["LW_N"] + 0; nl = ENVIRON["LW_NL"] + 0
  text = ENVIRON["LW_TEXT"]; nm = ENVIRON["LW_NAME"]; deol = ENVIRON["LW_EOL"]; bom = "\357\273\277"
}
{ L[NR] = $0 }
END {
  hasbom = n > 0 && substr(L[1], 1, 3) == bom
  if (hasbom) L[1] = substr(L[1], 4)
  haseol = n > 1 || (n == 1 && nl)
  crlf = haseol && L[1] ~ /\r$/
  if (op == "insert_first") {
    if (n == 0 || (n == 1 && !nl && L[1] == "" && !hasbom)) { L[1] = text eolsuffix(); n = 1; nl = 1 }
    else {
      pos = 1
      if (ltrim(strip(L[1])) ~ /^@charset/) {
        if (n == 1 && !nl) { L[1] = L[1] eolsuffix(); L[2] = text; n = 2; pos = 0 }
        else pos = 2
      }
      if (pos) { for (k = n; k >= pos; k--) L[k + 1] = L[k]; L[pos] = text eolsuffix(); n++ }
    }
  } else if (op == "remove_import") {
    for (i = 1; i <= n; i++) if (strip(L[i]) == text) { delline(i); found = 1; break }
    if (!found) {
      q = index(text, "\""); rest = substr(text, q + 1); q2 = index(rest, "\"")
      url = q && q2 ? "\"" substr(rest, 1, q2) : ""
      if (url != "") for (i = 1; i <= n; i++) {
        t = trim(strip(L[i]))
        if (index(t, "@import") == 1 && index(t, url) > 0) { delline(i); break }
      }
    }
  } else if (op == "set_pref_line") {
    i = findpref(nm)
    if (i) { L[i] = text (L[i] ~ /\r$/ ? "\r" : "") }
    else if (n > 0 && !nl) { L[n] = L[n] eolsuffix(); L[n + 1] = text; n++ }
    else { L[n + 1] = text eolsuffix(); n++; nl = 1 }
  } else if (op == "remove_pref" || op == "remove_prefix") {
    for (i = 1; i <= n; ) if (ispref(L[i], nm, op == "remove_prefix")) delline(i); else i++
  } else if (op == "pref_value" || op == "pref_line") {
    i = findpref(nm); if (!i) exit 1
    print (op == "pref_value" ? value(L[i]) : strip(L[i])); exit 0
  } else if (op == "has_line") {
    for (i = 1; i <= n; i++) if (strip(L[i]) == text) exit 0
    exit 1
  } else if (op == "has_pref") {
    exit findpref(nm) ? 0 : 1
  } else if (op == "any_pref") {
    for (i = 1; i <= n; i++) if (index(ltrim(strip(L[i])), "user_pref(") == 1) exit 0
    exit 1
  }
  if (n == 0) { if (hasbom) printf "%s", bom; exit 0 }
  for (i = 1; i <= n; i++) {
    line = L[i]; if (i == 1 && hasbom) line = bom line
    if (i < n || nl) printf "%s\n", line; else printf "%s", line
  }
}'

# edit OP FILE (FILE may be empty: absent file)
edit() {
  _op=$1 _f=${2:-}
  if [ -n "$_f" ] && [ -f "$_f" ]; then
    _n=$(awk -v BINMODE=3 'END { print NR }' "$_f")
    if [ -s "$_f" ] && [ -n "$(tail -c 1 "$_f")" ]; then _nl=0; else _nl=1; fi
  else
    _f=/dev/null _n=0 _nl=1
  fi
  LW_OP=$_op LW_N=$_n LW_NL=$_nl awk -v BINMODE=3 "$AWK_EDIT" "$_f"
}

pref_value() { LW_NAME=$1 edit pref_value "${2:-}"; }
pref_line() { LW_NAME=$1 edit pref_line "${2:-}"; }
has_pref() { LW_NAME=$1 edit has_pref "${2:-}"; }

die() { echo "$1" >&2; exit "${2:-1}"; }

# --- profiles ---------------------------------------------------------------
roots() {
  if [ -n "$root" ]; then echo "$root"; return; fi
  # Thunderbird keeps ~/.thunderbird where it exists; a new Linux profile goes
  # to the XDG config folder as .thunderbird (toolkit/xre/nsXREDirProvider.cpp).
  for r in "$HOME/.thunderbird" "${XDG_CONFIG_HOME:-$HOME/.config}/.thunderbird" \
           "$HOME/.var/app/org.mozilla.Thunderbird/.thunderbird" \
           "$HOME/.var/app/org.mozilla.Thunderbird/config/.thunderbird" \
           "$HOME/snap/thunderbird/common/.thunderbird" "$HOME/Library/Thunderbird"; do
    [ -f "$r/profiles.ini" ] && echo "$r"
  done
  return 0
}

# profiles ROOT: lines "default|-<TAB>name<TAB>dir" (the default first)
profiles() {
  tr -d '\r' < "$1/profiles.ini" | awk -F= -v root="$1" -v tab="$TAB" '
    /^\[/ { if (path != "") out(); s = $0; path = ""; name = ""; rel = 1; def = 0; next }
    s ~ /^\[Install/ && $1 == "Default" && inst == "" { inst = substr($0, 9) }
    s ~ /^\[Profile/ && $1 == "Path" { path = substr($0, 6) }
    s ~ /^\[Profile/ && $1 == "Name" { name = substr($0, 6) }
    s ~ /^\[Profile/ && $1 == "IsRelative" { rel = $2 == "1" }
    s ~ /^\[Profile/ && $1 == "Default" { def = $2 == "1" }
    function out() { P[++np] = path; N[np] = name; R[np] = rel; D[np] = def }
    END {
      if (path != "") out()
      for (i = 1; i <= np; i++) {
        isdef = inst != "" ? P[i] == inst : D[i]
        dir = R[i] ? root "/" P[i] : P[i]
        line = (isdef ? "default" : "-") tab (N[i] != "" ? N[i] : P[i]) tab dir
        if (isdef) print line; else rest = rest line "\n"
      }
      printf "%s", rest
    }'
}

all_profiles() { roots | while IFS= read -r r; do profiles "$r"; done; }

default_profile() {
  all_profiles | while IFS="$TAB" read -r def _ dir; do
    if [ "$def" = default ] && [ -d "$dir" ]; then echo "$dir"; break; fi
  done
}

ini_get() { # file section key
  [ -f "$1" ] || return 0
  tr -d '\r' < "$1" | awk -F= -v s="[$2]" -v k="$3" '/^\[/ { in_s = $0 == s; next } in_s && $1 == k { print substr($0, length(k) + 2); exit }'
}

tb_version() {
  _dir=$(ini_get "$1/compatibility.ini" Compatibility LastPlatformDir)
  _v=""
  [ -n "$_dir" ] && _v=$(ini_get "$_dir/application.ini" App Version)
  [ -n "$_v" ] || _v=$(ini_get "$1/compatibility.ini" Compatibility LastVersion | sed 's/_.*//')
  echo "$_v"
}

# Thunderbird holds a lock while it uses the profile: the lock symlink with
# its process id (Linux), .parentlock (macOS, seen with lsof), parent.lock
# opened without sharing (Windows, when this runs in Git Bash).
is_running() {
  if [ -L "$1/lock" ]; then
    _pid=$(ls -l "$1/lock" | sed -n 's/.*:+\{0,1\}\([0-9][0-9]*\)$/\1/p')
    [ -n "$_pid" ] && kill -0 "$_pid" 2>/dev/null && return 0
  fi
  if [ -f "$1/.parentlock" ] && command -v lsof >/dev/null 2>&1; then
    lsof "$1/.parentlock" >/dev/null 2>&1 && return 0
  fi
  if [ -f "$1/parent.lock" ]; then
    ( : < "$1/parent.lock" ) 2>/dev/null || return 0
  fi
  return 1
}

installed_version() {
  if [ -f "$1/$FOLDER/state.tsv" ]; then
    sed -n "s/^version$TAB//p" "$1/$FOLDER/state.tsv"
  fi
}

# --- staged changes (committed as one transaction) --------------------------
key() { printf '%s' "$1" | sed 's#/#__#g'; }
cur() { # rel: path of the current content, empty if absent
  _s="$work/f/$(key "$1")"
  if [ -f "$_s" ]; then echo "$_s"
  elif [ -f "$_s.absent" ]; then :
  elif [ -f "$p/$1" ]; then echo "$p/$1"
  fi
}
put() { # rel file|-   (- = the file goes)
  _s="$work/f/$(key "$1")"
  if [ "$2" = - ]; then rm -f "$_s"; : > "$_s.absent"
  else cp "$2" "$_s.tmp"; mv "$_s.tmp" "$_s"; rm -f "$_s.absent"
  fi
  grep -qxF "$1" "$work/changed" 2>/dev/null || echo "$1" >> "$work/changed"
}
edit_put() { # op rel [text]
  _c=$(cur "$2")
  LW_TEXT=${3:-} LW_EOL=lf edit "$1" "$_c" > "$work/e"
  put "$2" "$work/e"
}
note() { echo "  $1" >> "$work/notes"; }

rollback() {
  [ -f "$work/done" ] || return 0
  while IFS= read -r _rel; do
    _k=$(key "$_rel")
    if [ -f "$work/old/$_k" ]; then cp "$work/old/$_k" "$p/$_rel"; else rm -f "$p/$_rel"; fi
  done < "$work/done"
  if [ -f "$work/swapped" ] && [ ! -d "$p/$FOLDER" ] && [ -d "$p/$FOLDER.old" ]; then mv "$p/$FOLDER.old" "$p/$FOLDER"; fi
  rm -rf "$p/$FOLDER.new"
  if [ -f "$work/chrome_made" ]; then rmdir "$p/chrome" 2>/dev/null || true; fi
}

fail() { rollback; die "$(L "Something went wrong; nothing was changed. ($1)" "Etwas ist schiefgegangen; es wurde nichts geändert. ($1)")"; }

# commit KEEP_FOLDER(1|0): returns 1 if nothing had to change
commit() {
  : > "$work/done"
  _changes=0
  if [ -f "$work/changed" ]; then
    while IFS= read -r _rel; do
      _c=$(cur "$_rel")
      if [ -z "$_c" ]; then [ -f "$p/$_rel" ] && _changes=1
      elif [ ! -f "$p/$_rel" ] || ! cmp -s "$_c" "$p/$_rel"; then _changes=1
      fi
    done < "$work/changed"
  fi
  _folder=0
  if [ "$1" = 1 ]; then
    { [ -d "$p/$FOLDER" ] && diff -r "$work/folder" "$p/$FOLDER" >/dev/null 2>&1; } || _folder=1
  else
    [ -d "$p/$FOLDER" ] && _folder=1
  fi
  _cleanup=0
  for _x in $(cat "$work/cleanup" 2>/dev/null); do [ -e "$p/$_x" ] && _cleanup=1; done
  [ "$_changes$_folder$_cleanup" = 000 ] && return 1

  if [ ! -d "$p/chrome" ]; then mkdir "$p/chrome" || fail "chrome"; : > "$work/chrome_made"; fi
  if [ "$1" = 1 ] && [ "$_folder" = 1 ]; then
    rm -rf "$p/$FOLDER.new"
    cp -R "$work/folder" "$p/$FOLDER.new" || fail "$FOLDER"
  fi
  if [ -f "$work/changed" ]; then
    while IFS= read -r _rel; do
      _c=$(cur "$_rel")
      _k=$(key "$_rel")
      if [ -f "$p/$_rel" ]; then
        { [ -n "$_c" ] && cmp -s "$_c" "$p/$_rel"; } && continue
        cp "$p/$_rel" "$work/old/$_k" || fail "$_rel"
      elif [ -z "$_c" ]; then continue
      fi
      echo "$_rel" >> "$work/done"
      if [ -z "$_c" ]; then rm -f "$p/$_rel" || fail "$_rel"
      else
        { [ ! -f "$p/$_rel" ] || [ -w "$p/$_rel" ]; } || fail "$(L "$_rel is read-only" "$_rel ist schreibgeschützt")"
        { cp "$_c" "$p/$_rel.leeward-tmp" && mv -f "$p/$_rel.leeward-tmp" "$p/$_rel"; } || { rm -f "$p/$_rel.leeward-tmp"; fail "$_rel"; }
      fi
    done < "$work/changed"
  fi
  if [ "$_folder" = 1 ]; then
    rm -rf "$p/$FOLDER.old"
    if [ -d "$p/$FOLDER" ]; then mv "$p/$FOLDER" "$p/$FOLDER.old" || fail "$FOLDER"; fi
    : > "$work/swapped"
    if [ "$1" = 1 ]; then mv "$p/$FOLDER.new" "$p/$FOLDER" || fail "$FOLDER"; fi
  fi
  # Committed; leftovers are only reported.
  rm -rf "$p/$FOLDER.old" 2>/dev/null || note "$(L "Could not delete $p/$FOLDER.old." "Konnte $p/$FOLDER.old nicht löschen.")"
  for _x in $(cat "$work/cleanup" 2>/dev/null); do
    rm -rf "${p:?}/$_x" 2>/dev/null || note "$(L "Could not delete $p/$_x." "Konnte $p/$_x nicht löschen.")"
  done
  if [ "${chrome_created:-0}" = 1 ] && [ -d "$p/chrome" ]; then rmdir "$p/chrome" 2>/dev/null || true; fi
  return 0
}

# --- install record -----------------------------------------------------------
# read_state FILE: checks the format; records are read with grep later.
read_state() {
  _f=$(sed -n "s/^leeward-state$TAB//p" "$1")
  [ -n "$_f" ] || die "$(L "The install record $1 is damaged; Leeward cannot tell what to undo." "Das Installationsprotokoll $1 ist beschädigt; Leeward kann nicht erkennen, was rückgängig zu machen ist.")"
  [ "$_f" -le "$FORMAT" ] 2>/dev/null || die "$(L "A newer Leeward installed this profile. Use that version's installer." "Eine neuere Leeward-Version hat dieses Profil eingerichtet. Bitte deren Installationsprogramm verwenden.")"
  st_version=$(sed -n "s/^version$TAB//p" "$1")
  st_installed=$(sed -n "s/^installed$TAB//p" "$1")
  st_chrome=$(sed -n "s/^chrome-dir$TAB//p" "$1")
  st_prefs=$(sed -n "s/^prefs-file$TAB//p" "$1")
  grep "^import$TAB" "$1" > "$work/old_imports" || true
  grep "^pref$TAB" "$1" > "$work/old_prefs" || true
}

empty_state() {
  st_version="" st_installed="" st_chrome=created st_prefs=existed
  : > "$work/old_imports"; : > "$work/old_prefs"
}

# undo_import REL LINE CREATED: removes the line; a file Leeward created goes
# once it is empty again.
undo_import() {
  _c=$(cur "$1")
  [ -n "$_c" ] || return 0
  LW_TEXT=$2 edit remove_import "$_c" > "$work/u"
  if [ "$3" = created ] && [ ! -s "$work/u" ]; then put "$1" -
  else put "$1" "$work/u"
  fi
}

# undo_pref NAME VALUE ORIGINAL (on $work/prefs)
undo_pref() {
  _cv=$(pref_value "$1" "$work/prefs") || _cv=""
  if [ -z "$_cv" ] || [ "$_cv" = "$2" ]; then
    if [ "$3" = - ]; then LW_NAME=$1 edit remove_pref "$work/prefs" > "$work/p2"
    else LW_NAME=$1 LW_TEXT=$3 LW_EOL=lf edit set_pref_line "$work/prefs" > "$work/p2"
    fi
    mv "$work/p2" "$work/prefs"
  else
    note "$(L "You set $1 to $_cv yourself; that stays." "Du hast $1 selbst auf $_cv gestellt; das bleibt so.")"
  fi
}

write_state() { # file
  {
    printf '# Leeward install record: what its installer changed in this profile, so that any\n'
    printf '# Leeward uninstaller can undo exactly that. Do not edit.\n'
    printf 'leeward-state\t%s\n' "$FORMAT"
    printf 'version\t%s\n' "$version"
    printf 'installer\tinstall.sh %s\n' "$version"
    printf 'installed\t%s\n' "$new_installed"
    printf 'chrome-dir\t%s\n' "$st_chrome"
    printf 'prefs-file\t%s\n' "$st_prefs"
    cat "$work/new_imports" "$work/new_prefs"
  } > "$1"
}

# supported VERSION: a channel lists the version (gate-versions.txt), or its
# major is at least the lowest major of the channel that takes every newer
# version (gate-newer.txt), as the version gate in leeward.css does.
supported() {
  grep -qxF "$1" "$here/gate-versions.txt" && return 0
  _from=$(cat "$here/gate-newer.txt" 2>/dev/null) || _from=""
  _major=${1%%.*}
  [ -n "$_from" ] || return 1
  case "$_major" in ''|*[!0-9]*) return 1 ;; esac
  [ "$_major" -ge "$_from" ]
}

# The supported versions for messages, e.g. "153, 161 or newer".
supported_text() {
  _list=$(sed 's/\..*//' "$here/gate-versions.txt" | sort -un | tr '\n' ' ' | sed 's/ $//; s/ /, /g')
  _from=$(cat "$here/gate-newer.txt" 2>/dev/null) || _from=""
  if [ -n "$_from" ]; then
    _list="${_list:+$_list, }$(L "$_from or newer" "$_from oder neuer")"
  fi
  printf '%s' "$_list"
}

version_gt() { # a b: a > b (dotted numbers)
  awk -v a="$1" -v b="$2" 'BEGIN { na = split(a, x, "."); nb = split(b, y, "."); m = na > nb ? na : nb
    for (i = 1; i <= m; i++) { if ((x[i] + 0) > (y[i] + 0)) exit 0; if ((x[i] + 0) < (y[i] + 0)) exit 1 } exit 1 }'
}

# --- install ----------------------------------------------------------------
do_install() {
  p=$1
  [ -d "$p" ] || die "$(L "Profile folder not found: $p" "Profilordner nicht gefunden: $p")"
  is_running "$p" && die "$(L "Thunderbird is still running. Close Thunderbird and try again." "Thunderbird läuft noch. Schließe Thunderbird und versuche es erneut.")" 3
  tb=$(tb_version "$p")
  if [ -z "$tb" ] && [ "$force" -ne 1 ]; then
    die "$(L "The Thunderbird version of this profile is unknown. Start Thunderbird once with it, then try again." "Die Thunderbird-Version dieses Profils ist unbekannt. Starte Thunderbird einmal mit diesem Profil und versuche es dann erneut.")" 4
  fi
  if [ -n "$tb" ] && ! supported "$tb" && [ "$force" -ne 1 ]; then
    _sup=$(supported_text)
    die "$(L "Leeward $version does not support Thunderbird $tb (supported: $_sup). Update Thunderbird first; otherwise parts of it may look wrong. Use --force to install anyway." "Leeward $version unterstützt Thunderbird $tb nicht (unterstützt: $_sup). Aktualisiere zuerst Thunderbird; sonst kann es stellenweise falsch aussehen. Mit --force trotzdem installieren.")" 4
  fi
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  mkdir -p "$work/f" "$work/old" "$work/folder"
  : > "$work/notes"
  existed=0
  if [ -f "$p/$FOLDER/state.tsv" ]; then read_state "$p/$FOLDER/state.tsv"; existed=1
  else empty_state; [ -d "$p/chrome" ] && st_chrome=existed
  fi
  if [ "$existed" = 1 ] && version_gt "$st_version" "$version" && [ "$force" -ne 1 ]; then
    die "$(L "Leeward $st_version is installed; this package contains the older version $version. Use --force to install it anyway." "Leeward $st_version ist installiert; dieses Paket enthält die ältere Version $version. Mit --force trotzdem installieren.")" 5
  fi
  if [ "$existed" = 1 ]; then new_installed=$st_installed
  else new_installed=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  fi

  # Stylesheets: one @import line each, first in the file.
  : > "$work/new_imports"
  while IFS="$TAB" read -r rel line; do
    _c=$(cur "$rel")
    old=$(awk -F"$TAB" -v f="$rel" '$3 == f { print; exit }' "$work/old_imports")
    if [ -n "$old" ]; then
      created=$(printf '%s' "$old" | cut -f2)
      oldline=$(printf '%s' "$old" | cut -f4-)
      [ -n "$_c" ] || created=created
      if [ "$oldline" != "$line" ] || ! LW_TEXT=$line edit has_line "$_c"; then
        edit_put remove_import "$rel" "$oldline"
        edit_put insert_first "$rel" "$line"
      fi
    else
      if [ -n "$_c" ]; then created=existed; else created=created; fi
      edit_put insert_first "$rel" "$line"
    fi
    printf 'import\t%s\t%s\t%s\n' "$created" "$rel" "$line" >> "$work/new_imports"
  done < "$here/install-imports.tsv"
  while IFS="$TAB" read -r _ created rel line; do
    grep -q "^$rel$TAB" "$here/install-imports.tsv" && continue
    undo_import "$rel" "$line" "$created"
  done < "$work/old_imports"

  # Prefs in prefs.js, set once (the user may change them in Thunderbird
  # later); a pref the user's own user.js sets is left to it.
  _pj=$(cur prefs.js)
  if [ -n "$_pj" ]; then cp "$_pj" "$work/prefs"; else : > "$work/prefs"; fi
  [ "$existed" = 1 ] || { [ -n "$_pj" ] && st_prefs=existed || st_prefs=created; }
  _uj=$(cur user.js)
  : > "$work/wanted"
  while IFS="$TAB" read -r kind name js _; do
    [ "$kind" = required ] || [ "$recommended" = 1 ] || continue
    if has_pref "$name" "$_uj"; then
      if [ "$kind" = required ] && [ "$(pref_value "$name" "$_uj")" != "$js" ]; then
        note "$(L "Your user.js sets $name differently, so Thunderbird will not load Leeward." "Deine user.js setzt $name anders, darum lädt Thunderbird Leeward nicht.")"
      fi
      continue
    fi
    printf '%s\t%s\n' "$name" "$js" >> "$work/wanted"
  done < "$here/install-prefs.tsv"
  : > "$work/new_prefs"
  while IFS="$TAB" read -r _ name val orig; do
    js=$(awk -F"$TAB" -v n="$name" '$1 == n { print $2; exit }' "$work/wanted")
    # Light/dark and density of the user's look (set by the Windows setup)
    # stay as recorded: this installer has no look of its own.
    if [ -z "$js" ] && grep -qxF "$name" "$here/install-look-prefs.txt" 2>/dev/null; then
      printf 'pref\t%s\t%s\t%s\n' "$name" "$val" "$orig" >> "$work/new_prefs"
      continue
    fi
    if [ -z "$js" ]; then undo_pref "$name" "$val" "$orig"; continue; fi
    _cv=$(pref_value "$name" "$work/prefs") || _cv=""
    if [ "$_cv" = "$val" ] && [ "$js" != "$val" ]; then
      LW_NAME=$name LW_TEXT="user_pref(\"$name\", $js);" LW_EOL=lf edit set_pref_line "$work/prefs" > "$work/p2"
      mv "$work/p2" "$work/prefs"
      printf 'pref\t%s\t%s\t%s\n' "$name" "$js" "$orig" >> "$work/new_prefs"
    else
      printf 'pref\t%s\t%s\t%s\n' "$name" "$val" "$orig" >> "$work/new_prefs"
    fi
  done < "$work/old_prefs"
  while IFS="$TAB" read -r name js; do
    awk -F"$TAB" -v n="$name" '$2 == n { f = 1 } END { exit !f }' "$work/new_prefs" && continue
    orig=$(pref_line "$name" "$work/prefs") || orig=-
    printf 'pref\t%s\t%s\t%s\n' "$name" "$js" "$orig" >> "$work/new_prefs"
    LW_NAME=$name LW_TEXT="user_pref(\"$name\", $js);" LW_EOL=lf edit set_pref_line "$work/prefs" > "$work/p2"
    mv "$work/p2" "$work/prefs"
  done < "$work/wanted"
  if [ -n "$_pj" ] || [ -s "$work/prefs" ]; then put prefs.js "$work/prefs"; fi

  # Leeward's own folder: the stylesheets, the user's look and the record.
  # Files that belong to the user once installed (custom.css) are kept.
  while IFS= read -r f; do
    if [ -f "$p/$FOLDER/$f" ] && grep -qxF "$f" "$here/install-user-files.txt" 2>/dev/null; then
      cp "$p/$FOLDER/$f" "$work/folder/$f"
    else
      cp "$here/$FOLDER/$f" "$work/folder/$f"
    fi
  done < "$here/install-files.txt"
  write_state "$work/folder/state.tsv"

  chrome_created=0
  if commit 1; then
    if [ "$existed" = 0 ]; then L "Leeward $version is installed. Restart Thunderbird." "Leeward $version ist installiert. Starte Thunderbird neu."
    else L "Leeward was updated from $st_version to $version. Restart Thunderbird." "Leeward wurde von $st_version auf $version aktualisiert. Starte Thunderbird neu."
    fi
    echo
  else
    L "Leeward $version is already installed." "Leeward $version ist bereits installiert."
    echo
  fi
  cat "$work/notes"
  rm -rf "$work"
  trap - EXIT
}

# --- uninstall --------------------------------------------------------------
do_uninstall() {
  p=$1
  [ -d "$p" ] || die "$(L "Profile folder not found: $p" "Profilordner nicht gefunden: $p")"
  is_running "$p" && die "$(L "Thunderbird is still running. Close Thunderbird and try again." "Thunderbird läuft noch. Schließe Thunderbird und versuche es erneut.")" 3
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  mkdir -p "$work/f" "$work/old"
  : > "$work/notes"
  if [ -f "$p/$FOLDER/state.tsv" ]; then read_state "$p/$FOLDER/state.tsv"
  elif [ -d "$p/$FOLDER" ]; then
    # The folder without its record (deleted by hand): remove what can be recognised.
    empty_state; st_chrome=created; st_version=unknown
    for _rel in $SHEETS; do
      [ -f "$p/$_rel" ] || continue
      tr -d '\r' < "$p/$_rel" | grep '^[ 	]*@import.*"leeward/' | while IFS= read -r _l; do
        printf 'import\tcreated\t%s\t%s\n' "$_rel" "$_l" >> "$work/old_imports"
      done
    done
    note "$(L "The install record was missing; removed what could be recognised." "Das Installationsprotokoll fehlte; entfernt wurde, was sich erkennen ließ.")"
  else
    L "Leeward is not installed in this profile." "Leeward ist in diesem Profil nicht installiert."
    echo
    rm -rf "$work"; trap - EXIT
    return 0
  fi
  while IFS="$TAB" read -r _ created rel line; do
    undo_import "$rel" "$line" "$created"
  done < "$work/old_imports"
  _pj=$(cur prefs.js)
  if [ -n "$_pj" ]; then
    cp "$_pj" "$work/prefs"
    while IFS="$TAB" read -r _ name val orig; do undo_pref "$name" "$val" "$orig"; done < "$work/old_prefs"
    LW_NAME=leeward. edit remove_prefix "$work/prefs" > "$work/p2"
    mv "$work/p2" "$work/prefs"
    if [ "$st_prefs" = created ] && ! edit any_pref "$work/prefs"; then put prefs.js -; else put prefs.js "$work/prefs"; fi
  fi
  # Left by an install that was cut off (power loss) between its steps.
  echo "$FOLDER.new" >> "$work/cleanup"
  echo "$FOLDER.old" >> "$work/cleanup"
  chrome_created=0
  [ "$st_chrome" = created ] && chrome_created=1
  commit 0 || true
  L "Leeward ($st_version) was removed. Thunderbird looks as before after its next start." "Leeward ($st_version) wurde entfernt. Nach dem nächsten Start sieht Thunderbird wieder aus wie vorher."
  echo
  cat "$work/notes"
  rm -rf "$work"
  trap - EXIT
}

# --- main -------------------------------------------------------------------
case "$mode" in
  list)
    all_profiles | while IFS="$TAB" read -r def name dir; do
      [ -d "$dir" ] || continue
      v=$(installed_version "$dir")
      printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$dir" "$def" "$(tb_version "$dir" | sed 's/^$/-/')" "${v:--}"
    done
    ;;
  install)
    [ -n "$profile" ] || profile=$(default_profile)
    [ -n "$profile" ] || die "$(L "No Thunderbird profile found; use --profile PATH." "Kein Thunderbird-Profil gefunden; bitte --profile PFAD angeben.")" 2
    echo "$profile"
    do_install "$profile"
    echo
    L "Options (Settings > General > Config Editor, Boolean pref, applies at once):" "Optionen (Einstellungen > Allgemein > Konfiguration bearbeiten, Boolean-Einstellung, wirkt sofort):"
    echo
    while IFS="$TAB" read -r _pref _def _en _de; do
      printf '  %s (%s %s): %s\n' "$_pref" "$(L default Standard)" "$_def" "$(L "$_en" "$_de")"
    done < "$here/options.tsv"
    ;;
  uninstall)
    if [ -n "$profile" ]; then
      echo "$profile"
      do_uninstall "$profile"
    else
      found=0
      all_profiles | cut -f3 > "${TMPDIR:-/tmp}/leeward-profiles.$$"
      while IFS= read -r dir; do
        [ -d "$dir" ] && [ -n "$(installed_version "$dir")" ] || continue
        found=1
        echo "$dir"
        do_uninstall "$dir"
      done < "${TMPDIR:-/tmp}/leeward-profiles.$$"
      rm -f "${TMPDIR:-/tmp}/leeward-profiles.$$"
      [ "$found" = 1 ] || { L "Leeward is not installed in any Thunderbird profile." "Leeward ist in keinem Thunderbird-Profil installiert."; echo; }
    fi
    ;;
esac
