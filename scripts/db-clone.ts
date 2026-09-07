#!/usr/bin/env bun
/**
 * Copy a cloud Postgres database into a local one: `bun run db:clone`.
 *
 * Development against the hosted database is the arrangement this exists to
 * end. Every one of the five background loops sweeps on a timer, and each
 * sweep ends in a message to a person -- so a developer running the backend
 * against production shares a job table with it, and the two workers race for
 * rows whose loser is silent and whose winner posts to somebody's Slack. The
 * advisory locks in `app/core/locks.py` make that safe *within* a deployment;
 * they do not make it safe to point a laptop at one.
 *
 * The copy is a plain `pg_dump | psql`. There is no ORM-level export because
 * the schema is `Base.metadata` plus thirty-one migration scripts, and a
 * hand-rolled exporter is a second definition of the schema that drifts from
 * the first one silently.
 *
 *   SOURCE  CLOUD_DATABASE_URL   the cloud database, read-only as far as this
 *                                script is concerned
 *   TARGET  DATABASE_URL         the local database, dropped and rewritten
 *
 * Both are read from `backend/.env` unless already set in the environment, so
 * the ordinary case is that you set `CLOUD_DATABASE_URL` once beside the
 * `DATABASE_URL` you now point at localhost, and run this with no arguments.
 *
 * Flags:
 *   --schema-only / --data-only   passed through to pg_dump
 *   --keep                        do not drop the target schema first
 *   --allow-remote-target         see the safety check below; you almost
 *                                 certainly do not want this
 */

import { spawn } from "bun";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const BACKEND_ENV = path.resolve(ROOT, "backend", ".env");

/**
 * Read a `.env` file into a map, without exporting anything.
 *
 * Deliberately not `Bun.env` or a dotenv loader: this script reads two
 * connection strings and one of them is production. Loading the file into the
 * process environment would hand every child process both, and `pg_dump` does
 * not need to know where the local database is any more than `psql` needs the
 * cloud credentials.
 */
function readEnvFile(file: string): Map<string, string> {
  const values = new Map<string, string>();
  let contents: string;
  try {
    contents = readFileSync(file, "utf8");
  } catch {
    return values;
  }

  for (const line of contents.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const eq = trimmed.indexOf("=");
    if (eq <= 0) continue;
    const name = trimmed.slice(0, eq).trim().replace(/^export\s+/, "");
    let value = trimmed.slice(eq + 1).trim();
    // A quoted value is the common way to write a URL containing a `#`, which
    // would otherwise read as the start of a comment.
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    if (name) values.set(name, value);
  }
  return values;
}

const fileEnv = readEnvFile(BACKEND_ENV);

function setting(name: string): string | undefined {
  return process.env[name] ?? fileEnv.get(name);
}

/**
 * Render a connection string with its password removed.
 *
 * Everything this script prints is read by a person and may end up pasted into
 * an issue. `URL` gives back `***` for the password and keeps the host, which
 * is the part you actually need to see to confirm you are cloning the right
 * database.
 */
function redact(url: string): string {
  try {
    const parsed = new URL(url);
    if (parsed.password) parsed.password = "***";
    return parsed.toString();
  } catch {
    return "<unparseable connection string>";
  }
}

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]", ""]);

/**
 * Is this URL pointing at a database on this machine?
 *
 * The check is on the *target*, and it is the reason this script is safe to
 * run twice. The restore starts by dropping the `public` schema; a target of
 * the cloud database therefore erases production, and the two URLs differ by
 * one variable name in one file. An empty host means a Unix socket, which is
 * local by construction.
 */
function isLocalTarget(url: string): boolean {
  try {
    const parsed = new URL(url);
    return LOCAL_HOSTS.has(parsed.hostname) || parsed.hostname.endsWith(".localhost");
  } catch {
    return false;
  }
}

async function run(
  cmd: string[],
  opts: { stdin?: ReadableStream; stdout?: "pipe" } = {},
) {
  return spawn({
    cmd,
    stdin: opts.stdin ?? "inherit",
    stdout: opts.stdout ?? "inherit",
    stderr: "inherit",
    env: { ...process.env },
  });
}

function fail(message: string): never {
  console.error(`✗ ${message}`);
  process.exit(1);
}

const args = new Set(Bun.argv.slice(2));
const schemaOnly = args.delete("--schema-only");
const dataOnly = args.delete("--data-only");
const keep = args.delete("--keep");
const allowRemoteTarget = args.delete("--allow-remote-target");
if (args.size > 0) fail(`unrecognized argument(s): ${[...args].join(", ")}`);
if (schemaOnly && dataOnly) fail("--schema-only and --data-only are mutually exclusive");

const source = setting("CLOUD_DATABASE_URL");
const target = setting("DATABASE_URL");

if (!source) {
  fail(
    `CLOUD_DATABASE_URL is not set (looked in the environment and ${path.relative(ROOT, BACKEND_ENV)}).\n` +
      "  Set it to the cloud database you want to copy *from*.",
  );
}
if (!target) {
  fail(
    `DATABASE_URL is not set (looked in the environment and ${path.relative(ROOT, BACKEND_ENV)}).\n` +
      "  Set it to the local database you want to copy *into*.",
  );
}
if (target === source) {
  fail("DATABASE_URL and CLOUD_DATABASE_URL are the same database; refusing to clone onto the source.");
}
if (!isLocalTarget(target) && !allowRemoteTarget) {
  fail(
    `DATABASE_URL does not look local (${redact(target)}).\n` +
      "  This script drops the target's schema before restoring. Point DATABASE_URL at\n" +
      "  localhost, or pass --allow-remote-target if you are certain.",
  );
}

console.log(`▸ source: ${redact(source)}`);
console.log(`▸ target: ${redact(target)}`);

// A dump taken by an older pg_dump against a newer server is refused outright,
// and the message names the two versions rather than the fix, so it is worth
// pre-empting: Neon tracks a recent major and a distro's default client is
// often several behind.
const version = await run(["pg_dump", "--version"], { stdout: "pipe" });
console.log(`▸ ${(await new Response(version.stdout).text()).trim()}`);
await version.exited;

if (!keep && !dataOnly) {
  // Idempotence, so a half-finished clone can simply be re-run. `pg_dump`'s own
  // --clean emits per-object DROPs that fail noisily against an empty database
  // and miss anything the dump no longer contains; dropping the schema outright
  // leaves no residue from a previous, differently-shaped copy.
  console.log("▸ dropping target schema `public`");
  const reset = await run([
    "psql",
    target,
    "--quiet",
    "--set",
    "ON_ERROR_STOP=1",
    "--command",
    "DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;",
  ]);
  if ((await reset.exited) !== 0) fail("could not reset the target schema");
}

console.log("▸ copying");

const dumpArgs = [
  "pg_dump",
  source,
  // The cloud objects are owned by the provider's role (`neondb_owner` on Neon),
  // which does not exist locally -- restoring with ownership therefore fails on
  // every object, and with GRANTs on every one that has an ACL. The local copy
  // is owned by whoever runs the restore, which is what you want anyway.
  "--no-owner",
  "--no-privileges",
  // A managed provider's dump carries COMMENT ON EXTENSION lines that only its
  // superuser may issue. They are noise here -- the schema Locus uses is plain
  // tables -- and dropping them keeps the restore's error output meaning
  // something.
  "--no-comments",
  "--quote-all-identifiers",
];
if (schemaOnly) dumpArgs.push("--schema-only");
if (dataOnly) dumpArgs.push("--data-only");

// Streamed rather than buffered: a dump held in memory is bounded by the size
// of the database, and `communication_events` grows without limit by design.
const dump = await run(dumpArgs, { stdout: "pipe" });
const restore = await run(["psql", target, "--quiet", "--output", "/dev/null"], {
  stdin: dump.stdout,
});

const [dumpCode, restoreCode] = await Promise.all([dump.exited, restore.exited]);
if (dumpCode !== 0) fail(`pg_dump exited with ${dumpCode}`);
if (restoreCode !== 0) fail(`psql exited with ${restoreCode}`);

/**
 * Report what landed, exactly.
 *
 * This is the check, not a courtesy. `psql` is run without ON_ERROR_STOP on
 * purpose -- a cross-provider dump carries a handful of statements the local
 * role cannot issue, and aborting on the first one would fail every clone --
 * but the cost of that choice is that `psql` exits 0 having skipped whatever
 * it could not run. A restore that produced the schema and no rows is then
 * indistinguishable from a good one until the first page loads empty.
 *
 * Counted with `query_to_xml` rather than `pg_stat_user_tables.n_live_tup`,
 * which is an estimate maintained by autovacuum and reads zero for every table
 * on a database restored seconds ago -- an approximation that is wrong in
 * exactly this situation is worse than no report at all.
 */
const counts = await run([
  "psql",
  target,
  "--tuples-only",
  "--no-align",
  "--command",
  `SELECT relname || ' ' || (
            xpath(
              '/row/c/text()',
              query_to_xml(
                format('SELECT count(*) AS c FROM %I.%I', schemaname, relname),
                false, true, ''
              )
            )
          )[1]::text::bigint AS n
     FROM pg_stat_user_tables
    ORDER BY n DESC, relname`,
]);
if ((await counts.exited) !== 0) fail("restore finished but the target could not be read back");

console.log("✓ clone complete");
