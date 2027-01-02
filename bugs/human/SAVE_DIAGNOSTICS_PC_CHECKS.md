# PC checks: Save Diagnostics

Work: `extension/src/diagnosticsDump.ts`. The cloud ran the real extension code on a sample project with a stand-in for
VS Code; these steps check it in VS Code on Windows. An agent on the PC runs these. No model run is needed. Install the
new build first.

- [ ] On every screen, the hamburger menu beside Refresh has Save Diagnostics. Choose it on Status: a progress
      notification names what is being read, then the screen and a notification give the file's full path.
- [ ] Copy Path and Copy JSON Path in the notification put the two paths on the clipboard. Open opens the Markdown file.
- [ ] Both files are in the tool's data folder, under `reports\<today>\`, not in the project.
- [ ] Open the Contacts project, wait for its check, and save again. VS Code stays usable while it saves. Record the time
      and the size of both files: ______
- [ ] In the JSON file, search for the first 12 characters of a saved service key: nothing is found.
- [ ] `files` in the JSON lists `keys.dpapi` with "holds keys or secrets" and without its text.
- [ ] With Python's path set to a wrong file, Save Diagnostics still writes both files, and "What failed" names the cause.
- [ ] Hand the Markdown file's path to an AI tool and ask what is wrong with the project. Its answer names real causes.

Record the outcome: tick the boxes here, and write each failure as a new report in `bugs/`. Delete this file when every
box is ticked.
