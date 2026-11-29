// Synthetic registry for the concatenated-value case (config audit drift #8).
export const PANEL_SCHEMA_STRINGS = {
  'panel.schema.title': 'Schema',
  'panel.schema.timeline.empty.body': 'No timeline data when the database ' +
    'has no rows yet. Run a query to ' +
    "start one.",
  /* block comment with a 'quote' inside */
  "panel.schema.quote": 'It\'s \u201cready\u201d',
  tooltip: `Refresh`,
} as const;

export function label(flag: boolean): string {
  return flag ? 'Yes' : 'No';
}
