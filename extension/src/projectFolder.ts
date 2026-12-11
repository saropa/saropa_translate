/*
 * Where the tool keeps its folder inside a project: <project>/.saropa/translate/. The one TypeScript
 * definition of that path; the Python side is hub/project_folder.py, which also moves a folder from the
 * old place. `.saropa/` is shared by every Saropa tool, so only the `translate/` folder inside it is ours.
 *
 * No imports, so every module can use it.
 */

/** The shared Saropa folder of a project. */
export const SHARED_FOLDER = ".saropa";
/** The tool's folder inside the shared one. */
export const PROJECT_SUBFOLDER = "translate";
/** The tool's folder, relative to the project, with forward slashes (git paths and watch patterns). */
export const PROJECT_FOLDER = `${SHARED_FOLDER}/${PROJECT_SUBFOLDER}`;
/** The folder used before; a project that still has it is a project of this tool until the tool moves it. */
export const OLD_PROJECT_FOLDER = ".saropa-translate";
