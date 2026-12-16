# shellcheck shell=bash
# Cloudflare Access service token for curl — source this file, then call cf_access_curl like curl.
# Same rules as cf_access.py in this directory (file format, env variables, host limit). Keep them in step.
#
#   . "$REPO/tools/access/cf-access.sh"
#   cf_access_curl -s --max-time 20 "$PUBLIC_URL/api/health"
#
# The two headers are added only when every URL on the command line is https on the web host
# (shade01.shade-signals.com, or CF_ACCESS_HOSTS=a,b). No token configured: plain curl.
# The secret is handed to curl through a config stream, not argv, so it does not show in ps.

_cf_trim() {   # prints $1 without leading/trailing whitespace
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  printf '%s' "${s%"${s##*[![:space:]]}"}"
}

_cf_access_token() {   # sets _cf_id _cf_secret _cf_hosts (the caller declares them local); false if no token
  local file="${CF_ACCESS_TOKEN_FILE:-$HOME/.config/shade01/access-token}" line k v b1="" b2="" nb=0
  local re='^[A-Za-z0-9._-]+$'
  _cf_id="" _cf_secret="" _cf_hosts=""
  if [ -r "$file" ]; then
    case "$(stat -c %a "$file" 2>/dev/null)" in
      *00|"") ;;
      *) echo "cf-access: $file is readable by others - chmod 600 it" >&2 ;;
    esac
    while IFS= read -r line || [ -n "$line" ]; do
      line="$(_cf_trim "${line%$'\r'}")"
      case "$line" in ''|'#'*) continue ;; esac
      case "$line" in 'export '*) line="$(_cf_trim "${line#export }")" ;; esac
      case "$line" in
        *=*)
          k="$(_cf_trim "${line%%=*}")"; v="$(_cf_trim "${line#*=}")"
          case "$v" in
            \"*\") v="${v#\"}"; v="${v%\"}" ;;
            \'*\') v="${v#\'}"; v="${v%\'}" ;;
          esac
          case "$k" in
            CF_ACCESS_CLIENT_ID) _cf_id="$v" ;;
            CF_ACCESS_CLIENT_SECRET) _cf_secret="$v" ;;
            CF_ACCESS_HOSTS) _cf_hosts="$v" ;;
          esac ;;
        *)
          nb=$((nb + 1))
          if [ "$nb" = 1 ]; then b1="$line"; elif [ "$nb" = 2 ]; then b2="$line"; fi ;;
      esac
    done < "$file"
    [ -z "$_cf_id" ] && _cf_id="$b1"
    [ -z "$_cf_secret" ] && _cf_secret="$b2"
  fi
  [ -n "${CF_ACCESS_CLIENT_ID:-}" ] && _cf_id="$CF_ACCESS_CLIENT_ID"
  [ -n "${CF_ACCESS_CLIENT_SECRET:-}" ] && _cf_secret="$CF_ACCESS_CLIENT_SECRET"
  [ -n "${CF_ACCESS_HOSTS:-}" ] && _cf_hosts="$CF_ACCESS_HOSTS"
  _cf_hosts="${_cf_hosts:-shade01.shade-signals.com}"
  if [ -n "$_cf_id$_cf_secret" ] && ! { [[ "$_cf_id" =~ $re ]] && [[ "$_cf_secret" =~ $re ]]; }; then
    echo "cf-access: token is incomplete or has unexpected characters - not used" >&2
    _cf_id="" _cf_secret=""
  fi
  [ -n "$_cf_id" ]
}

_cf_access_wanted() {   # $1 = url, $2 = comma-separated hosts
  local h="$1" x
  case "$h" in https://*) ;; *) return 1 ;; esac
  case "$h" in *[@\\[:space:]]*) return 1 ;; esac      # userinfo or anything odd: no headers
  h="${h#https://}"; h="${h%%[/?#]*}"; h="${h%%:*}"; h="${h,,}"
  local IFS=,
  for x in $2; do
    x="${x//[[:space:]]/}"
    [ -n "$x" ] && [ "$h" = "${x,,}" ] && return 0
  done
  return 1
}

cf_access_curl() {
  local _cf_id _cf_secret _cf_hosts a urls=0 ok=1
  if _cf_access_token; then
    for a in "$@"; do
      case "$a" in
        http://*|https://*) urls=$((urls + 1)); _cf_access_wanted "$a" "$_cf_hosts" || ok=0 ;;
      esac
    done
    if [ "$urls" -gt 0 ] && [ "$ok" = 1 ]; then
      curl -K <(printf 'header = "CF-Access-Client-Id: %s"\nheader = "CF-Access-Client-Secret: %s"\n' "$_cf_id" "$_cf_secret") "$@"
      return
    fi
  fi
  curl "$@"
}
