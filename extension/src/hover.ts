/*
 * Hover in code (WOW 9): English, every language and problems for the text under the cursor in Dart
 * and TypeScript files.
 *
 * Stub (W1-A): extension.ts already calls hoverProviders(), so W2-19 only fills this file. It returns
 * nothing to register yet. No vscode import here until W2-19 needs one.
 */

/** Something extension.ts disposes on deactivation. */
export interface HoverRegistration {
  dispose(): void;
}

/** The hover providers to register; none until W2-19 builds them. */
export function hoverProviders(): HoverRegistration[] {
  return [];
}
