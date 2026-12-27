// A second `node --test` reporter, added only under a publish (publish_log.node_env):
// one event line per finished test, in the marker format of publish_log.EVENT. Why a
// reporter: parsing the readable report would count suites as tests and break on any
// output a test prints.

// Must equal publish_log.EVENT (a unit test compares them).
const EVENT = "\x02@event@";

function formatFailure(details) {
  const err = details?.error;
  if (!err) return "";
  const parts = [];
  const msg = String(err.message || err.cause?.message || err).trim().split("\n")[0];
  if (msg) parts.push(msg);
  if (err.expected !== undefined || err.actual !== undefined) {
    parts.push(`expected=${JSON.stringify(err.expected)} actual=${JSON.stringify(err.actual)}`);
  }
  const stack = String(err.stack || err.cause?.stack || "");
  const loc = stack.match(/(?:at\s+.*?\(?|file:\/\/\/?)([A-Za-z0-9_./\\-]+\.(?:test\.)?[cm]?[jt]sx?:\d+(?::\d+)?)/);
  if (loc?.[1]) parts.push(`at ${loc[1]}`);
  return parts.join(" | ").slice(0, 400);
}

export default async function* progress(source) {
  for await (const { type, data } of source) {
    // Only finished tests count; a describe() block is a "suite" and is left out.
    if (type !== "test:pass" && type !== "test:fail") continue;
    const failed = type === "test:fail";
    const detail = failed ? formatFailure(data.details) : "";
    if (data.details?.type === "suite") {
      // A suite that failed by itself (a hook threw) has no failed test to name.
      if (failed && data.details?.error?.failureType !== "subtestsFailed") {
        yield `${EVENT}${JSON.stringify({ kind: "error", name: data.name, detail })}\n`;
      }
      continue;
    }
    // skip and todo are true or a reason string, so test for presence.
    const skipped = data.skip !== undefined || data.todo !== undefined;
    const outcome = skipped ? "skip" : failed ? "fail" : "pass";
    yield `${EVENT}${JSON.stringify({ kind: "test", name: data.name, outcome, ...(detail ? { detail } : {}) })}\n`;
  }
}