/*
 * Keeps the output of a child process without copying all of it on every chunk.
 *
 * Fix: the check and run children kept their output as `text = (text + chunk).slice(-max)`. Once the
 * text reached the cap, every chunk copied the whole cap (about 20 ms per 4 KB chunk at 50 million
 * characters), so one large answer blocked the extension host and VS Code warned that the extension
 * "took a very long time to complete its last operation". Chunks are now kept as a list and joined
 * once, when the text is read.
 *
 * No vscode import.
 */

/** The last `max` characters of a stream of chunks, with a push cost that does not grow with `max`. */
export class TailBuffer {
  private chunks: string[] = [];
  /** Index of the oldest chunk still needed; earlier ones are cleared and later compacted away. */
  private head = 0;
  /** Characters held from `head` on (may exceed `max` by part of the oldest chunk). */
  private held = 0;
  /** Characters pushed in all, so a caller can tell that the start was dropped. */
  private total = 0;

  constructor(private readonly max: number) {}

  /** True once more than `max` characters arrived: `text()` no longer holds the start. */
  get overflowed(): boolean {
    return this.total > this.max;
  }

  /** Take one chunk. Whole chunks that fall outside the tail are let go. */
  push(chunk: string): void {
    this.chunks.push(chunk);
    this.held += chunk.length;
    this.total += chunk.length;
    // The oldest chunk goes only while the rest still fills the tail.
    while (this.held - this.chunks[this.head].length >= this.max) {
      this.held -= this.chunks[this.head].length;
      // Cleared at once so its memory can be freed before the list is compacted.
      this.chunks[this.head] = "";
      this.head += 1;
    }
    // Compacted only when half the list is spent: removing from the front each time would be linear.
    if (this.head > 1024 && this.head * 2 > this.chunks.length) {
      this.chunks = this.chunks.slice(this.head);
      this.head = 0;
    }
  }

  /** The kept text: joined here, once. */
  text(): string {
    const joined = this.chunks.slice(this.head).join("");
    // The oldest kept chunk may reach back past the cap.
    return joined.length > this.max ? joined.slice(-this.max) : joined;
  }
}
