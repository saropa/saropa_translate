// A second `node --test` reporter, added only under a publish (publish_log.node_env):
// one event line per finished test, in the marker format of publish_log.EVENT. Why a
// reporter: parsing the readable report would count suites as tests and break on any
// output a test prints.

// Must equal publish_log.EVENT (a unit test compares them).
const EVENT = "\x02@event@";

export default async function* progress(source) {
  for await (const { type, data } of source) {
    // Only finished tests count; a describe() block is a "suite" and is left out.
    if (type !== "test:pass" && type !== "test:fail") continue;
    const failed = type === "test:fail";
    if (data.details?.type === "suite") {
      // A suite that failed by itself (a hook threw) has no failed test to name.
      if (failed && data.details?.error?.failureType !== "subtestsFailed") {
        yield `${EVENT}${JSON.stringify({ kind: "error", name: data.name })}\n`;
      }
      continue;
    }
    // skip and todo are true or a reason string, so test for presence.
    const skipped = data.skip !== undefined || data.todo !== undefined;
    const outcome = skipped ? "skip" : failed ? "fail" : "pass";
    yield `${EVENT}${JSON.stringify({ kind: "test", name: data.name, outcome })}\n`;
  }
}
