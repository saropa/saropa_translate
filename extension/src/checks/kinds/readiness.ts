/*
 * Check kind "readiness": proves each link of the Translate path without translating anything.
 *
 * `translate.py readiness <folder> --extension-version X --json` (readiness.v1) is read only: it starts no model,
 * opens no connection and writes nothing. The scheduler runs every check with the environment
 * pageGate.childEnvFor builds for a Translate click (the one check that carries an owner signal; every other check keeps
 * the inherited environment, see pageGate OwnerSignal), so the guard block of the answer is the proof that a click from
 * this window would not be refused as an AI agent session. The helper, the engine and the join of the answer with them
 * are read by the screen (screens/tabs/translateReady.ts), since only the extension host knows the helper's status.
 *
 * Runs at start-up, after every project check (which registers the open folder), and when the window regains focus.
 */
import { CheckContext, CheckDefinition, CheckFailed } from "../types";
import { isAgentMarker, ownerSpawnLeaks } from "../../pageGate";
import { ReadinessDoc, isReadinessDoc } from "../../screens/tabs/translateReady";

/** Read the answer; anything but readiness.v1 is a failure with one plain line (the tool files may be older). */
export function parseReadiness(json: unknown, stderr: string): ReadinessDoc {
  if (!isReadinessDoc(json)) {
    throw new CheckFailed("The tool files did not report the translation readiness, so they may be older than this extension.", stderr);
  }
  return json;
}

/** The check itself. */
export async function runReadiness(ctx: CheckContext): Promise<ReadinessDoc> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const args = ["readiness", ctx.project.folder, ...(ctx.extensionVersion ? ["--extension-version", ctx.extensionVersion] : []), "--json"];
  const out = await ctx.cli(args);
  return withSpawnPolicyProof(withSpawnEnvProof(parseReadiness(out.json, out.stderr), ctx.env), ctx.parentEnv);
}

/**
 * The guard proof for the spawn policy (pageGate OwnerSignal): the window's inherited environment is run through every
 * owner-signaled spawn builder; a marker one of them still carries fails the guard (that is a path that would be
 * refused as an agent session). Markers in the inherited environment itself, and in a spawn with no owner signal, are
 * expected and never fail it. Without the inherited environment (tests, old hosts) the doc is returned as it is.
 */
export function withSpawnPolicyProof(doc: ReadinessDoc, parent: Record<string, string | undefined> | undefined): ReadinessDoc {
  const leaks = parent ? ownerSpawnLeaks(parent) : [];
  if (!leaks.length) {
    return doc;
  }
  return { ...doc, guard: { ok: false, markers: [...new Set([...doc.guard.markers, ...leaks])] } };
}

/**
 * Bug fix: the guard proof rested only on the Python child's reading of its own environment, so it said nothing about
 * what this window really hands to its children (a name the Python list lacks, or a spawn path that skipped the strip,
 * could not show). The environment the check was spawned with (the one a click gets) is inspected here as well, with the
 * same marker rule the strip uses; a marker in either reading makes the guard fail, which is what shows the Reload
 * Window fix. The stripping policy itself is unchanged.
 */
export function withSpawnEnvProof(doc: ReadinessDoc, env: Record<string, string | undefined> | undefined): ReadinessDoc {
  const left = Object.keys(env ?? {}).filter((k) => env?.[k] !== undefined && isAgentMarker(k));
  if (!left.length) {
    return doc;
  }
  // Union, in the order found, without repeats: the screen counts them.
  const markers = [...new Set([...doc.guard.markers, ...left])];
  return { ...doc, guard: { ok: false, markers } };
}

// A result older than a minute counts as stale when a screen opens or the window regains focus: the guard, the graphics
// card lock and the project's registration change while the window stays open.
export const kind: CheckDefinition<ReadinessDoc> = {
  kind: "readiness",
  needsFolder: true,
  run: runReadiness,
  triggers: { startup: true, focus: true, maxAgeMs: 60_000, after: ["project"] },
};
