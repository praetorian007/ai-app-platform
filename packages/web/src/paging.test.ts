import { describe, expect, it } from "vitest";

import { everyPage, MOST_PAGES, type Page } from "./paging";

function pages(...contents: string[][]): (cursor: string | null) => Promise<Page<string>> {
  return (cursor) => {
    const index = cursor === null ? 0 : Number(cursor);
    const next = index + 1 < contents.length ? String(index + 1) : null;
    return Promise.resolve({ data: contents[index] ?? [], pagination: { next_cursor: next } });
  };
}

describe("everyPage", () => {
  it("reads one page when the list ends there", async () => {
    const cursors: (string | null)[] = [];
    const read = pages(["a", "b"]);

    const entries = await everyPage((cursor) => {
      cursors.push(cursor);
      return read(cursor);
    });

    expect(entries).toEqual(["a", "b"]);
    expect(cursors).toEqual([null]);
  });

  it("follows each cursor until the list ends, keeping the order", async () => {
    const cursors: (string | null)[] = [];
    const read = pages(["a", "b"], ["c"], ["d", "e"]);

    const entries = await everyPage((cursor) => {
      cursors.push(cursor);
      return read(cursor);
    });

    expect(entries).toEqual(["a", "b", "c", "d", "e"]);
    expect(cursors).toEqual([null, "1", "2"]);
  });

  it("treats a missing cursor as the end of the list", async () => {
    const entries = await everyPage(() => Promise.resolve({ data: ["only"], pagination: {} }));

    expect(entries).toEqual(["only"]);
  });

  it("fails rather than loops when the list never ends", async () => {
    let reads = 0;
    const endless = () => {
      reads += 1;
      return Promise.resolve({ data: ["again"], pagination: { next_cursor: "more" } });
    };

    await expect(everyPage(endless, 3)).rejects.toThrow("The list did not end within 3 pages.");
    expect(reads).toBe(3);
  });

  it("gives up after a thousand pages by default", async () => {
    let reads = 0;
    const endless = () => {
      reads += 1;
      return Promise.resolve({ data: [], pagination: { next_cursor: "more" } });
    };

    await expect(everyPage(endless)).rejects.toThrow(`within ${String(MOST_PAGES)} pages`);
    expect(reads).toBe(MOST_PAGES);
  });

  it("passes on a failed read", async () => {
    const failing = () => Promise.reject(new Error("offline"));

    await expect(everyPage(failing)).rejects.toThrow("offline");
  });
});
