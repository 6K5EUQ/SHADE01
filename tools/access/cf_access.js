// Cloudflare Access service token for requests to the public web host — Node / Electron main.
// Same rules as cf_access.py in this directory (file format, env variables, host limit). Keep them in step.
//
//   const cfAccess = require('.../tools/access/cf_access.js');
//   fetch(url, { headers: { ...cfAccess.headers(url) } });        // main-process requests
//   cfAccess.installOnSession(session.defaultSession);            // renderer loads (img/video/fetch) from the web host
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');

const ID_HEADER = 'CF-Access-Client-Id';
const SECRET_HEADER = 'CF-Access-Client-Secret';
const DEFAULT_HOSTS = ['shade01.shade-signals.com'];
const KEYS = ['CF_ACCESS_CLIENT_ID', 'CF_ACCESS_CLIENT_SECRET', 'CF_ACCESS_HOSTS'];
const RECHECK_MS = 5000;
const VALUE = /^[A-Za-z0-9._-]+$/;
let cache = { at: null, key: null, val: { id: null, secret: null, hosts: DEFAULT_HOSTS } };
const warned = new Set();

const tokenPath = () => process.env.CF_ACCESS_TOKEN_FILE || path.join(os.homedir(), '.config', 'shade01', 'access-token');

function warn(msg) {
  if (warned.has(msg)) return;
  warned.add(msg);
  try { console.error('cf_access: ' + msg); } catch (_) { /* no stderr */ }
}

function parse(text) {
  const out = {};
  const bare = [];
  for (let line of String(text).split(/\r?\n/)) {
    line = line.trim();
    if (!line || line.startsWith('#')) continue;
    if (line.startsWith('export ')) line = line.slice(7).trimStart();
    const i = line.indexOf('=');
    if (i < 0) { bare.push(line); continue; }
    const k = line.slice(0, i).trim();
    let v = line.slice(i + 1).trim();
    if (v.length >= 2 && v[0] === v[v.length - 1] && (v[0] === '"' || v[0] === "'")) v = v.slice(1, -1);
    if (KEYS.includes(k)) out[k] = v;
  }
  KEYS.slice(0, 2).forEach((k, n) => { if (!(k in out) && bare[n] !== undefined) out[k] = bare[n]; });
  return out;
}

function readFile(p) {
  try {
    if (fs.statSync(p).mode & 0o077) warn(p + ' is readable by others - chmod 600 it');
    return parse(fs.readFileSync(p, 'utf8'));
  } catch (_) {
    return {};
  }
}

function load() {
  const now = Date.now();
  const p = tokenPath();
  const key = [p, ...KEYS.map((k) => process.env[k] || '')].join('\n');
  if (cache.at !== null && cache.key === key && now - cache.at < RECHECK_MS) return cache.val;
  const conf = readFile(p);
  for (const k of KEYS) if (process.env[k]) conf[k] = process.env[k];
  let id = conf.CF_ACCESS_CLIENT_ID || null;
  let secret = conf.CF_ACCESS_CLIENT_SECRET || null;
  if ((id || secret) && !(id && secret && VALUE.test(id) && VALUE.test(secret))) {
    warn('token is incomplete or has unexpected characters - not used');
    id = secret = null;
  }
  const hosts = String(conf.CF_ACCESS_HOSTS || '').split(',').map((h) => h.trim().toLowerCase()).filter(Boolean);
  cache = { at: now, key, val: { id, secret, hosts: hosts.length ? hosts : DEFAULT_HOSTS } };
  return cache.val;
}

function wanted(url) {
  try {
    const u = new URL(url);
    return u.protocol === 'https:' && load().hosts.includes(u.hostname.toLowerCase());
  } catch (_) {
    return false;
  }
}

// The two headers for url, or {} (no token, another host, not https).
function headers(url) {
  const t = load();
  if (!t.id || !wanted(url)) return {};
  return { [ID_HEADER]: t.id, [SECRET_HEADER]: t.secret };
}

// Electron: add the headers to what the windows of this session load from the web host, and only from it.
// The URL filter keeps every other request (127.0.0.1 backend, tiles, Pi5) out of this listener.
// A session has one onBeforeSendHeaders listener — this takes it.
function installOnSession(ses) {
  const urls = load().hosts.map((h) => 'https://' + h + '/*');
  ses.webRequest.onBeforeSendHeaders({ urls }, (details, callback) => {
    let add = {};
    try { add = headers(details.url); } catch (_) { /* leave the request as it is */ }
    callback({ requestHeaders: { ...details.requestHeaders, ...add } });
  });
  return urls;
}

module.exports = { ID_HEADER, SECRET_HEADER, DEFAULT_HOSTS, tokenPath, parse, load, wanted, headers, installOnSession };
