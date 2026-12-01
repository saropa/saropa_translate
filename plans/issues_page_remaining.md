# Issues page: remaining work

Status: Open. Follow-up of `plans/history/2026.12/2026.12.01/issues_page_per_project.md` (backend and extension tab done).

## Items

- [ ] Daemon view `issues` and actions (list, add, note, close), so the screen needs no per-click process.
- [ ] Job failures as an issue source (a failed translation or check job raises an issue, closed when a later run passes).
- [ ] Paging of `issues list` for a project with a long history (`list` returns every issue today); tied to the daemon view.
- [ ] Real-window screenshots of the tab, every state, three themes, 1280x800 and 380 px (LOCAL, owner).
- [ ] Two writers hitting the database at once, tested against a real second process (the first-writer race has a unit test with a simulated second connection only).
