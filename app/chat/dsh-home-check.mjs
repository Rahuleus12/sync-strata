// 12/07 engine 3 (Sync-Strata 0.2.0, m1207-dsh-guard): before the launcher starts dsh, find what makes dsh's workspace registry
// fail on every start.  When it fails, sessionController never comes up and the chat page shows
// "session/list: active Service "sessionController" is unavailable" with an empty list (a user's report, 12/06: they had the AI in
// dsh delete chats as files, and the PC went down meanwhile).  Read against dsh 0.2.0-rc.2 (the one 0.1.3 to 0.2.0 ship):
//   - cordis does not retry a service whose start threw (cordis lib/index.js 1359-1362), and sessionController needs
//     workspaceRegistry (dsh-api-session-controller lib/index.js 2816-2828), whose start opens storages/workspace.json and lists
//     every session header (dsh-workspace lib/index.js 376-394).
//   - workspace.json: not JSON (a BOM too), a foreign unit header or version, a record or the global slot off its schema, or an
//     inconsistent registry, throws (dsh-storage-json 91-114, dsh-storage-domain 366-383, dsh-workspace 202-268, 745-749, 831-855).
//     A missing file is an empty registry that dsh builds again from the session headers (dsh-storage-json 181-190,
//     dsh-workspace 384-387, 756-800).
//   - sessions/: dsh skips a record it cannot decode, but throws for (dsh-session-persistence-jsonl lib/index.js)
//       flat-file    a *.jsonl or *.jsonl.zstd right in a project folder (3436-3439)
//       compression  a plain session[.vN].jsonl in a session folder, with or without zstd records beside it: dsh's list checks
//                    every session folder for the other encoding first and throws for any (3443-3451, 3336-3349)
//       retired      a header with sandboxMode or approvalPolicy (797-799, 3065)
//       generation   a header version other than its file name's (3068)
//       identity     a header whose id and cwd name another place: a folder renamed, moved or copied (3384-3394)
//       duplicate    one id in two places (3047)
// Only these are named; nothing else is.  It reads the records' first line (id, cwd), never their text.
// 12/07 01:xx (engine 2's review R1, review-sess-fix-e2-1207.md): a copy of dsh's rules can drift from dsh (a dsh update, a
// mistake in the copy), and then a sound registry or sound chats would be moved at every start.  So --apply moves an item only
// with dsh's own word for it:
//   - dsh.log since the last check (--log, --log-from: the size it had then) has dsh's start error of that kind (CAUSES below:
//     dsh writes a plugin that did not start to stderr, dsh-app-boot lib/index.js 4009-4019, and dsh_host.py appends it to dsh.log)
//   - the dsh is 0.2.0-rc.2, the one these rules were read from (--dsh-pkg, its package.json)
//   - fewer than half of the sessions are named (any kind; more than 3 and most of them: held, as a drifted rule is likelier)
// Otherwise it only reports.  --apply also empties the trash chat-purge.mjs leaves (DSH_HOME/.sync-trash; only it writes there).
// --force moves without dsh's word (the tests; by hand).
//   node dsh-home-check.mjs --home <DSH_HOME> [--quarantine <dir> --apply [--log <dsh.log> --log-from <bytes>] [--dsh-pkg <file>]
//                           [--force]]   -> one JSON line on stdout
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { pathToFileURL } from "node:url";

export const SESSION_FORMAT_VERSION = 4;                       // dsh-session lib/index.js 56
export const DSH_VERSION = "0.2.0-rc.2";                        // the dsh these rules were read from
const ZSTD_LOG = /^session(?:\.v([1-9][0-9]*))?\.jsonl\.zstd$/u;   // dsh-session-format 464 + the zstd suffix (jsonl 761-775)
const PLAIN_LOG = /^session(?:\.v([1-9][0-9]*))?\.jsonl$/u;
export const TRASH = ".sync-trash";

// ---------------------------------------------------------------------------------------------------------------- path names
// Copied from dsh-session-persistence-jsonl lib/index.js 853-893 (encodeSegment, projectKey): the place dsh expects a session at.
export function encodeSegment(raw) {
  if (raw.length === 0) throw new Error("cannot encode an empty path segment");
  if (raw === ".") return "~002E";
  if (raw === "..") return "~002E~002E";
  let out = "";
  for (let i = 0; i < raw.length; i++) {
    const code = raw.charCodeAt(i);
    const ch = String.fromCharCode(code);
    if (ch !== "~" && /^[A-Za-z0-9._-]$/.test(ch)) out += ch;
    else out += "~" + code.toString(16).toUpperCase().padStart(4, "0");
  }
  return out;
}
export function projectKey(cwd) {
  if (cwd.length === 0) throw new Error("cannot encode an empty project path");
  let readable = "";
  let separatorRun = false;
  for (let i = 0; i < cwd.length; i++) {
    const code = cwd.charCodeAt(i);
    const ch = String.fromCharCode(code);
    if (ch === "/" || ch === "\\" || ch === ":") {
      if (!separatorRun) readable += "-";
      separatorRun = true;
    } else if (ch !== "~" && /^[A-Za-z0-9._-]$/.test(ch)) {
      readable += ch;
      separatorRun = false;
    } else {
      readable += "~" + code.toString(16).toUpperCase().padStart(4, "0");
      separatorRun = false;
    }
  }
  return `--${(readable.replace(/^-+/, "") || "root").slice(0, 251)}--`;
}
const logName = (version) => (version === 0 ? "session.jsonl" : `session.v${version}.jsonl`) + ".zstd";
export function expectedLogPath(root, cwd, id, version) {
  return path.join(root, cwd === undefined ? "_no-cwd" : projectKey(cwd), encodeSegment(id), logName(version));
}

// ---------------------------------------------------------------------------------------------------------------- workspace.json
const isObj = (v) => typeof v === "object" && v !== null && !Array.isArray(v);
const strArr = (v) => Array.isArray(v) && v.every((x) => typeof x === "string");
const optStrArr = (o, k) => !Object.hasOwn(o, k) || strArr(o[k]);

/** Why dsh's workspace registry would not start from this file, or null (also when there is no file). */
export function workspaceProblem(file) {
  let text;
  try { text = fs.readFileSync(file, "utf8"); } catch (e) { return e.code === "ENOENT" ? null : `cannot be read (${e.code || e.message})`; }
  let doc;
  try { doc = JSON.parse(text); } catch { return "not valid JSON"; }        // a BOM fails here too, as in dsh (readFile utf8 keeps it)
  if (typeof doc !== "object" || doc === null) return "not a JSON object";
  const { unit, global: g, tables } = doc;
  if (!isObj(unit) || unit.name !== "workspace" || typeof unit.version !== "number") return "missing or foreign unit header";
  if (unit.version !== 2) return `stored version ${unit.version} != 2`;
  if (typeof tables !== "object" || tables === null || Array.isArray(tables)) return "tables is not an object";
  const raw = tables.workspaces;
  if (raw !== undefined && (typeof raw !== "object" || raw === null || Array.isArray(raw))) return "table 'workspaces' is not an object";
  const table = new Map();
  for (const [id, r] of Object.entries(raw || {})) {
    if (!isObj(r) || typeof r.path !== "string" || typeof r.title !== "string" || !strArr(r.sessionIds)
      || typeof r.createdAt !== "string" || typeof r.updatedAt !== "string") return `workspace record '${id}' does not match its schema`;
    table.set(id, r);
  }
  let state = { initialized: false, workspaceIds: [], archivedSessionIds: [], pinnedSessionIds: [] };
  if (g !== null && g !== undefined) {
    if (!isObj(g) || typeof g.initialized !== "boolean" || !strArr(g.workspaceIds) || !optStrArr(g, "archivedSessionIds")
      || !optStrArr(g, "pinnedSessionIds") || (Object.hasOwn(g, "defaultWorkspaceId") && typeof g.defaultWorkspaceId !== "string"))
      return "the registry state does not match its schema";
    if (Object.hasOwn(g, "pendingMutation")) {
      const p = g.pendingMutation;
      if (!isObj(p) || !["create", "delete"].includes(p.operation) || typeof p.workspaceId !== "string") return "the pending mutation does not match its schema";
    }
    state = g;
  }
  const pending = state.pendingMutation;
  if (pending !== undefined) {                                   // dsh-workspace 745-749: recovered by dropping the record
    if (state.workspaceIds.includes(pending.workspaceId)) return `pending ${pending.operation} workspace '${pending.workspaceId}' is still present in registry order`;
    table.delete(pending.workspaceId);
  }
  const order = new Set();                                       // dsh-workspace 831-855
  for (const id of state.workspaceIds) {
    if (order.has(id)) return `registry order repeats workspace '${id}'`;
    if (!table.has(id)) return `registry order references missing workspace '${id}'`;
    order.add(id);
  }
  if (state.initialized && order.size !== table.size) return `workspace '${[...table.keys()].find((id) => !order.has(id))}' is absent from registry order`;
  const paths = new Map();
  const owner = new Map();
  for (const [id, r] of table) {
    if (paths.has(r.path)) return `path is claimed by both workspace '${paths.get(r.path)}' and workspace '${id}'`;
    paths.set(r.path, id);
    for (const sid of r.sessionIds) {
      if (owner.has(sid)) return `session '${sid}' is accounted by both workspace '${owner.get(sid)}' and workspace '${id}'`;
      owner.set(sid, id);
    }
  }
  return null;
}

// ---------------------------------------------------------------------------------------------------------------- sessions/
/** The first line of a zstd record (its header), or undefined when it cannot be decoded (dsh skips those: jsonl 3294-3326). */
export function firstZstdLine(file) {
  let fd;
  try { fd = fs.openSync(file, "r"); } catch { return undefined; }
  try {
    for (const size of [65536, 1048576]) {
      const buf = Buffer.alloc(size);
      const n = fs.readSync(fd, buf, 0, size, 0);
      if (n === 0) return undefined;
      let out;
      try {
        out = zlib.zstdDecompressSync(buf.subarray(0, n));   // node decodes the first frame only; a cut later frame is not an error
      } catch {
        if (n < size) return undefined;   // the whole file is read and does not decode
        continue;                         // the first frame may be longer than this
      }
      const nl = out.indexOf(10);
      if (nl >= 0) return out.subarray(0, nl).toString("utf8");
      if (n < size) return undefined;
    }
    return undefined;
  } finally { fs.closeSync(fd); }
}

const samePlace = (a, b) => { try { return fs.realpathSync.native(a) === fs.realpathSync.native(b); } catch { return false; } };
const dirs = (p) => fs.readdirSync(p, { withFileTypes: true });

/** Everything under <home>/sessions that makes dsh's session list throw: [{kind, path, reason}]. */
export function sessionProblems(home) {
  const root = path.resolve(home, "sessions");
  const out = [];
  const seen = new Map();
  let projects;
  try { projects = dirs(root).filter((e) => e.isDirectory()); } catch (e) { return e.code === "ENOENT" ? out : [{ kind: "unreadable", path: root, reason: e.code || e.message }]; }
  for (const pe of projects) {
    const project = path.join(root, pe.name);
    let entries;
    try { entries = dirs(project); } catch (e) { out.push({ kind: "unreadable", path: project, reason: e.code || e.message }); continue; }
    for (const e of entries) {
      if (e.isFile() && (e.name.endsWith(".jsonl") || e.name.endsWith(".jsonl.zstd")))
        out.push({ kind: "flat-file", path: path.join(project, e.name), reason: "a session record right in a project folder" });
    }
    for (const se of entries.filter((e) => e.isDirectory())) {
      const dir = path.join(project, se.name);
      let files;
      try { files = dirs(dir); } catch (e) { out.push({ kind: "unreadable", path: dir, reason: e.code || e.message }); continue; }
      let latest;
      for (const f of files) {
        const z = ZSTD_LOG.exec(f.name);
        if (z) { const v = z[1] === undefined ? 0 : Number(z[1]); if (!latest || v > latest.version) latest = { version: v, file: path.join(dir, f.name) }; continue; }
        if (PLAIN_LOG.test(f.name)) out.push({ kind: "compression", path: path.join(dir, f.name), reason: "a plain record beside the zstd ones" });
      }
      if (!latest) continue;
      const line = firstZstdLine(latest.file);
      if (line === undefined) continue;
      let h;
      try { h = JSON.parse(line); } catch { continue; }
      if (!isObj(h)) continue;
      if (Object.hasOwn(h, "sandboxMode") || Object.hasOwn(h, "approvalPolicy")) { out.push({ kind: "retired", path: dir, reason: "the header uses retired policy fields" }); continue; }
      if (!Number.isSafeInteger(h.version) || h.version < 0) continue;                    // malformed: dsh skips it
      if (h.version !== latest.version) { out.push({ kind: "generation", path: dir, reason: `file v${latest.version}, header v${h.version}` }); continue; }
      if (h.version > SESSION_FORMAT_VERSION) continue;                                    // a newer dsh's: skipped
      if (h.type !== "session" || typeof h.id !== "string" || h.id.length === 0) continue;
      if (h.cwd !== undefined && (typeof h.cwd !== "string" || !path.isAbsolute(h.cwd) || h.cwd.length === 0)) continue;
      const want = expectedLogPath(root, h.cwd, h.id, h.version);
      if (latest.file !== want && !samePlace(latest.file, want)) { out.push({ kind: "identity", path: dir, reason: "its header names another place (renamed, moved or copied)" }); continue; }
      let mtime = 0;
      try { mtime = fs.statSync(latest.file).mtimeMs; } catch { /* 0 */ }
      if (!seen.has(h.id)) seen.set(h.id, []);
      seen.get(h.id).push({ dir, mtime });
    }
  }
  // 12/07 (review R4): one id in two places: the record written last stays, the others are named (ties: by path), whatever the
  // order the folders are read in
  for (const places of seen.values()) {
    if (places.length < 2) continue;
    places.sort((a, b) => b.mtime - a.mtime || (a.dir < b.dir ? -1 : a.dir > b.dir ? 1 : 0));
    for (const p of places.slice(1)) out.push({ kind: "duplicate", path: p.dir, reason: "the same session is also at another place, written later" });
  }
  return out;
}

export function checkDshHome(home) {
  const ws = path.join(home, "storages", "workspace.json");
  const items = [];
  const wp = workspaceProblem(ws);
  if (wp) items.push({ kind: "workspace", path: ws, reason: wp });
  const sp = sessionProblems(home);
  // a guard against this copy of dsh's rules drifting from dsh: when most of the sessions are named, it is more likely the rule
  // than the files, so none of them is moved (the page still shows dsh's own error).  12/07 (review R1 c): every kind, not only
  // identity
  const named = sp.filter((x) => x.kind !== "unreadable");
  let held = 0;
  if (named.length > 3 && named.length * 2 > countSessions(home)) { held = named.length; for (const x of named) x.hold = true; }
  items.push(...sp);
  return { items, held };
}
function countSessions(home) {
  let n = 0;
  try { for (const p of dirs(path.join(home, "sessions")).filter((e) => e.isDirectory())) n += dirs(path.join(home, "sessions", p.name)).filter((e) => e.isDirectory()).length; } catch { /* none */ }
  return n;
}

// ---------------------------------------------------------------------------------------------------------------- moving
export function removeTree(p) {
  // dsh makes attachments read-only: on Windows a read-only file cannot be removed until it is writable again
  try {
    const st = fs.lstatSync(p);
    if (st.isDirectory()) for (const n of fs.readdirSync(p)) removeTree(path.join(p, n));
    else fs.chmodSync(p, 0o666);
  } catch { return false; }
  try { fs.rmSync(p, { recursive: true, force: true }); return true; } catch { return false; }
}

/** Empty DSH_HOME/.sync-trash (what chat-purge.mjs moved out and could not finish removing). */
export function clearTrash(home) {
  const t = path.join(home, TRASH);
  let n = 0;
  let names = [];
  try { names = fs.readdirSync(t); } catch { return 0; }
  for (const name of names) if (removeTree(path.join(t, name))) n++;
  return n;
}

/** Move each item (not held) to <qdir>/<its path under home>; a path that cannot be renamed there goes to
 *  <home>/.sync-quarantine/<qdir's name>/ (the same drive).  .sync-workspace.json goes with workspace.json, so the launcher
 *  registers its default folder again in the rebuilt registry. */
export function quarantine(home, items, qdir) {
  const moved = [];
  const errors = [];
  // 12/07 (review R6): quarantine.json is written again after each move, so what was moved stays listed when the launcher's
  // time runs out in the middle (it reads these files then)
  const note = (base) => {
    const f = path.join(base, "quarantine.json");
    try {
      fs.writeFileSync(f + ".tmp", JSON.stringify({ at: new Date().toISOString(), home, moved: moved.filter((m) => m.base === base) }, null, 1));
      fs.renameSync(f + ".tmp", f);
    } catch { /* none */ }
  };
  const go = (from, kind, reason) => {
    const rel = path.relative(home, from);
    for (const base of [qdir, path.join(home, ".sync-quarantine", path.basename(qdir))]) {
      const to = path.join(base, rel);
      try {
        fs.mkdirSync(path.dirname(to), { recursive: true });
        fs.renameSync(from, to);
        moved.push({ kind, from, to, reason, base });
        note(base);
        return true;
      } catch (e) {
        if (e.code !== "EXDEV") { errors.push({ kind, path: from, error: e.code || e.message }); return false; }
      }
    }
    return false;
  };
  for (const it of items) {
    if (it.hold || it.noproof || it.kind === "unreadable") continue;
    if (!fs.existsSync(it.path)) continue;                 // a folder already moved with another item
    if (go(it.path, it.kind, it.reason) && it.kind === "workspace") {
      const mark = path.join(home, ".sync-workspace.json");
      if (fs.existsSync(mark)) go(mark, "workspace-mark", "registered again with the rebuilt registry");
    }
  }
  return { moved, errors };
}

// ---------------------------------------------------------------------------------------------------------------- dsh.log
// dsh's start error of each kind (the messages: dsh-storage-json / dsh-storage-domain / dsh-workspace for the registry,
// dsh-session-persistence-jsonl 799, 3047, 3078, 3393 and its encodingMismatch / legacyLayout for the sessions).
export const CAUSES = {
  workspace: /unit 'workspace'|workspace domain is inconsistent|domain 'workspace'/,
  "flat-file": /unsupported flat-file layout/,
  compression: /but this backend is configured for compression/,
  retired: /retired policy baseline/,
  generation: /session generation filename identifies/,
  identity: /corrupt session log ".*" and cwd identify/,
  duplicate: /duplicate JSONL session id/,
};
const CAUSE = new RegExp(Object.values(CAUSES).map((r) => r.source).join("|"));

/** The lines of dsh.log from byte `from` (the whole when the file is shorter now: started anew), the last 256 KiB at most. */
function logLines(logFile, from = 0) {
  let fd;
  try { fd = fs.openSync(logFile, "r"); } catch { return { lines: [], size: 0 }; }
  try {
    const size = fs.fstatSync(fd).size;
    const start = Math.max(from <= size ? from : 0, size - 262144);
    const buf = Buffer.alloc(size - start);
    fs.readSync(fd, buf, 0, buf.length, start);
    return { lines: buf.toString("utf8").split(/\r?\n/), size };
  } catch { return { lines: [], size: 0 }; } finally { fs.closeSync(fd); }
}

/** 12/07 (review R7): a line to show and to send to the author, with what could be the user's: every "quoted" part (paths, ids,
 *  V8's quote of the text it could not parse), long 'quoted' parts and unquoted absolute paths are cut out; 200 characters. */
export function plainError(line) {
  return line
    .replace(/"(?:[^"\\]|\\.)*"/g, '"…"')                                       // paths, ids, V8's quote of the text
    .replace(/'(?:file:\/\/|[A-Za-z]:[\\/]|\\\\|\/)[^'\n]*'/g, "'<path>'")        // a 'quoted' path, spaces and all
    .replace(/(?:file:\/\/\/?)?(?:[A-Za-z]:[\\/]|\\\\)[^\s"'()]*/g, "<path>")   // unquoted Windows paths
    .replace(/(^|[\s(=])\/(?:[^\s"'()/]+\/)+[^\s"'()]*/g, "$1<path>")           // unquoted POSIX paths
    .replace(/'[^'\s]{25,}'/g, "'…'")                                           // other long 'quoted' names
    .slice(0, 200);
}

// The lines of dsh's start error the page shows (the relay's GET /m/chat/dsh-health): only the rules above, at most `max` lines,
// each through plainError.
export function dshStartErrors(logFile, max = 3) {
  return logLines(logFile).lines.filter((l) => CAUSE.test(l)).slice(-max).map(plainError);
}

/** The kinds dsh's start errors in dsh.log since byte `from` name, and the log's size now. */
export function startErrorKinds(logFile, from = 0) {
  const { lines, size } = logLines(logFile, from);
  const kinds = Object.keys(CAUSES).filter((k) => lines.some((l) => CAUSES[k].test(l)));
  return { kinds, size };
}

/** The version in dsh's package.json, or null. */
export function dshVersion(pkgFile) {
  try { const v = JSON.parse(fs.readFileSync(pkgFile, "utf8")).version; return typeof v === "string" ? v : null; } catch { return null; }
}

// ---------------------------------------------------------------------------------------------------------------- the launcher's call
function main(argv) {
  const arg = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : undefined; };
  const home = arg("--home");
  const qdir = arg("--quarantine");
  const apply = argv.includes("--apply");
  const force = argv.includes("--force");
  const logFile = arg("--log");
  const from = Number(arg("--log-from") || 0);
  const pkg = arg("--dsh-pkg");
  const say = (o) => process.stdout.write(JSON.stringify(o) + "\n");
  if (!home || (apply && !qdir) || !Number.isFinite(from) || from < 0) {
    say({ ok: false, error: "usage: --home <DSH_HOME> [--quarantine <dir> --apply [--log <dsh.log> --log-from <bytes>] [--dsh-pkg <file>] [--force]]" });
    return 2;
  }
  const seen = logFile ? startErrorKinds(logFile, from) : { kinds: [], size: 0 };
  const version = pkg ? dshVersion(pkg) : null;
  if (!fs.existsSync(home)) { say({ ok: true, home, items: [], held: 0, moved: [], errors: [], trash: 0, quarantine: null, log_size: seen.size, version }); return 0; }
  const { items, held } = checkDshHome(home);
  // 12/07 (review R1): moved only with dsh's own word for the kind, and only for the dsh the rules were read from
  let skipped = null;
  if (apply && !force) {
    if (version !== DSH_VERSION) skipped = `dsh ${version || "(version unknown)"} is not ${DSH_VERSION}: only reported`;
    for (const it of items) if (skipped || !seen.kinds.includes(it.kind)) it.noproof = true;
    if (!skipped && items.some((it) => it.noproof && !it.hold && it.kind !== "unreadable"))
      skipped = "dsh.log since the last check has no start error of some kinds named: those only reported";
  }
  const r = apply ? quarantine(home, items, qdir) : { moved: [], errors: [] };
  const trash = apply ? clearTrash(home) : 0;            // after the moves (review R6: the time is spent on what matters first)
  say({ ok: true, home, items, held, moved: r.moved, errors: r.errors, trash, quarantine: r.moved.length ? qdir : null,
    evidence: seen.kinds, skipped, log_size: seen.size, version });
  return 0;
}
if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) process.exitCode = main(process.argv.slice(2));
