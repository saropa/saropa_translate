/*
 * Saropa Workspace (WS26 design 7): a Release Board group, through Workspace's exported
 * `addBoardGroup({id, label, items()})` (its commands/boardOutside.ts, apiVersion 1).
 *
 * The group lists, per project and language, what still keeps the translations from a release:
 * texts translated wrongly first, then those not translated yet. Workspace keeps at most 20 items of plain text (its
 * board/outside.ts cleanItems), and its items link only to https pages, so each item names the
 * project and language for a person to open in Saropa Translate.
 *
 * No vscode import: Workspace's API and the project list are handed in.
 */
import { TranslateProject } from "../suiteApi";
import { Translate } from "../types";

/** Workspace's extension id. */
export const WORKSPACE_EXTENSION = "saropa.saropa-workspace";
/** The group id (public: Workspace keys the group by it). */
export const BOARD_GROUP_ID = "saropaTranslate.languages";
/** Workspace keeps at most this many items in a group. */
export const MAX_BOARD_ITEMS = 20;

/** One board item (Workspace's OutsideItem without a URL). */
export interface BoardItem {
  title: string;
  detail?: string;
}

/** The items: one per project and language with texts translated wrongly or not translated yet, worst first. */
export function boardItems(projects: TranslateProject[], t: Translate): BoardItem[] {
  const rows = projects.flatMap((p) => p.languages.filter((l) => l.broken > 0 || l.missing > 0).map((l) => ({ p, l })));
  rows.sort((a, b) => b.l.broken - a.l.broken || b.l.missing - a.l.missing || a.p.name.localeCompare(b.p.name)
    || a.l.locale.localeCompare(b.l.locale));
  return rows.slice(0, MAX_BOARD_ITEMS).map(({ p, l }) => ({
    title: t("{project}: {language}", { project: p.name, language: l.name }),
    detail: t("{broken} translated wrongly, {missing} not translated yet, of {total} texts", { broken: l.broken, missing: l.missing, total: l.total }),
  }));
}

/** Workspace's API when it speaks version 1 and has addBoardGroup, else null. */
export function usableWorkspace(exports: unknown): { addBoardGroup(p: unknown): { dispose(): unknown } } | null {
  const api = exports as { apiVersion?: unknown; addBoardGroup?: unknown } | null | undefined;
  return api && api.apiVersion === 1 && typeof api.addBoardGroup === "function"
    ? api as { addBoardGroup(p: unknown): { dispose(): unknown } } : null;
}

/** The group provider handed to addBoardGroup. */
export function boardGroup(list: () => Promise<TranslateProject[]>, t: Translate) {
  return {
    id: BOARD_GROUP_ID,
    label: t("Translations"),
    async items(): Promise<BoardItem[]> {
      try {
        return boardItems(await list(), t);
      } catch {
        // Workspace shows nothing for a group that fails; an empty list says the same without an error.
        return [];
      }
    },
  };
}
