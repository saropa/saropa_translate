/*
 * Test doubles for the check and run tests (W1-A): fake timers that advance by hand, and a fake child
 * process for an injected spawn. No real process, timer wait or file is used.
 */
import { EventEmitter } from "node:events";
import { ChildProcess, SpawnOptions } from "node:child_process";

import { Timers } from "../../src/checks/watch";

/** Timers that fire only when the test advances the clock. */
export class FakeTimers implements Timers {
  now = 0;
  private next = 1;
  private readonly due = new Map<number, { at: number; fn: () => void }>();

  setTimeout(fn: () => void, ms: number): unknown {
    const id = this.next++;
    this.due.set(id, { at: this.now + ms, fn });
    return id;
  }

  clearTimeout(handle: unknown): void {
    this.due.delete(handle as number);
  }

  /** Move the clock and fire every timer that came due, in time order. */
  advance(ms: number): void {
    const end = this.now + ms;
    for (;;) {
      const ready = [...this.due.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!ready) {
        break;
      }
      this.due.delete(ready[0]);
      this.now = ready[1].at;
      ready[1].fn();
    }
    this.now = end;
  }

  /** Timers still waiting. */
  get pending(): number {
    return this.due.size;
  }
}

/** Let pending promise callbacks run (several rounds, for chains of awaits). */
export async function flush(rounds = 10): Promise<void> {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/** A stream double with the two methods the code uses. */
class FakeStream extends EventEmitter {
  setEncoding(): this {
    return this;
  }
}

/** One fake child: the test writes its output and ends it. */
export class FakeChild extends EventEmitter {
  readonly stdout = new FakeStream();
  readonly stderr = new FakeStream();
  stdinText: string | null = null;
  readonly stdin = Object.assign(new EventEmitter(), { end: (text: string) => { this.stdinText = text; } });
  killed = false;
  pid = undefined;

  kill(): boolean {
    this.killed = true;
    // A killed child closes with no code, as a real one does after a signal.
    setImmediate(() => this.emit("close", null, "SIGTERM"));
    return true;
  }

  out(text: string): this {
    this.stdout.emit("data", text);
    return this;
  }

  err(text: string): this {
    this.stderr.emit("data", text);
    return this;
  }

  close(code: number): void {
    this.emit("close", code, null);
  }
}

/** A spawn double that records each call and hands back a FakeChild. */
export class FakeSpawn {
  readonly calls: { file: string; args: string[]; options: SpawnOptions; child: FakeChild }[] = [];

  readonly spawn = (file: string, args: string[], options: SpawnOptions): ChildProcess => {
    const child = new FakeChild();
    this.calls.push({ file, args, options, child });
    return child as unknown as ChildProcess;
  };

  get last(): { file: string; args: string[]; options: SpawnOptions; child: FakeChild } {
    return this.calls[this.calls.length - 1];
  }
}
