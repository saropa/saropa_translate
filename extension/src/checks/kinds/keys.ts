/*
 * Check kind "keys": whether a service key is stored, `translate.py keys list --json` (docs/contracts/
 * keys-list.md). Never the key, nor any part of one.
 *
 * Exit 1 means the key store cannot be used on this system (Mac, Linux; owner ruling O6 pending): that
 * is a result, not a failure, and the Engines tab says keys are not available there.
 *
 * No vscode import.
 */
import { CheckContext, CheckDefinition, CheckFailed, KeysList } from "../types";

/** What the keys kind stores. */
export interface KeysData {
  /** False when the key store cannot be used on this system. */
  available: boolean;
  /** One row per engine that needs a key or has one stored (empty when neither). */
  keys: KeysList;
  /** Why keys are not available (one line), or null. */
  line: string | null;
}

export const KEYS_ARGS = ["keys", "list", "--json"];

/** True when every item has the key-list shape. */
function isKeysList(doc: unknown): doc is KeysList {
  return Array.isArray(doc) && doc.every((r) => r && typeof r === "object" && typeof (r as { engine?: unknown }).engine === "string"
    && typeof (r as { stored?: unknown }).stored === "boolean");
}

/** The check: one read of the key list. */
export async function runKeys(ctx: CheckContext): Promise<KeysData> {
  const result = await ctx.cli(KEYS_ARGS);
  if (result.reason === "exit" && result.code === 0 && isKeysList(result.json)) {
    // needs_key may be absent from an older tool; absent means the model table did not say.
    return { available: true, keys: result.json.map((r) => ({ ...r, needs_key: r.needs_key === true })), line: null };
  }
  // Exit 1: the store does not work on this system (contract). Shown as "not available", not as failed.
  if (result.reason === "exit" && result.code === 1) {
    const line = result.stderr.split(/\r?\n/).map((l) => l.trim()).find(Boolean) || null;
    return { available: false, keys: [], line };
  }
  throw new CheckFailed(result.stderr.split(/\r?\n/).find((l) => l.trim())?.trim().slice(0, 300) || "The key list gave no result.",
    result.stdout + result.stderr);
}

export const kind: CheckDefinition<KeysData> = {
  kind: "keys",
  run: runKeys,
  // Only when Engines opens (its tab lists the kind) and after a key change (the controller asks then).
  triggers: { maxAgeMs: 10 * 60 * 1000 },
  needsFolder: false,
};
