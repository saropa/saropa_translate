/**
 * Who is ahead of a waiting helper job: the one source for the "queued behind" fact. The run bar (extension.ts
 * withBehind) and the Activity rows (screens/tabs/activity.ts) both read it, so the two never count differently.
 */

/** The fields of a job row this count reads. */
export interface BehindJob {
  job_id: string;
  state: string;
  project: string;
  position?: number;
  /** The place in real run order (a newer helper); it differs from position when a click passes a blocked job. */
  run_order?: number | null;
}

/** Where a waiting job stands: its real run order, else (an older helper) its place in the line. */
export function placeOf(job: { position?: number; run_order?: number | null }): number | undefined {
  return typeof job.run_order === "number" ? job.run_order : job.position;
}

/** Who is ahead: the project that runs now (else the head of the line), and how many jobs run before this one. */
export interface Behind {
  project: string | null;
  ahead: number;
}

/**
 * The running jobs plus each queued job that runs sooner are ahead of *job*; the project named is the running
 * job's, else the head of the line. Null when nothing is ahead. The caller decides which states ask (a job that runs
 * or ended has nobody ahead of it).
 * Why a pure function: the helper runs one job at a time, and the same count must word the run bar and the Activity row.
 */
export function behindOf(job: BehindJob, jobs: readonly BehindJob[]): Behind | null {
  const others = jobs.filter((j) => j.job_id !== job.job_id);
  const running = others.filter((j) => j.state === "running");
  // A queued job counts as ahead only when both positions are known, so a helper without positions never overcounts.
  // Counted in run order, so a click that passes a blocked job is ahead of it, not behind it.
  const at = placeOf(job);
  const queuedAhead = others.filter((j) => j.state === "queued" && typeof placeOf(j) === "number"
    && typeof at === "number" && placeOf(j)! < at);
  const first = running[0] ?? [...queuedAhead].sort((a, b) => placeOf(a)! - placeOf(b)!)[0];
  const ahead = running.length + queuedAhead.length;
  return ahead === 0 ? null : { project: first?.project || null, ahead };
}
