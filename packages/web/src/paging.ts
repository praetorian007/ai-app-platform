// Reading every page of a paged list (the template's 21-api.md, Pagination), for a page that offers
// the whole list, such as a list a person chooses from that can be filtered by typing (40-ui.md).

/** The most entries the API gives in one page, so a whole list takes as few requests as it can. */
export const PAGE_LIMIT = 200;
/** The most pages read before giving up, so a cursor that never ends stops with an error. */
export const MOST_PAGES = 1000;

/** One page of a list, as the API's list endpoints return it. */
export interface Page<T> {
  data: T[];
  pagination: { next_cursor?: string | null };
}

/**
 * Every entry of a paged list, reading a page at a time until the list says there is no more.
 * `read` fetches the page that starts at the cursor it is given, or the first page for `null`.
 * A list that has not ended within `mostPages` pages is an error rather than an endless loop.
 */
export async function everyPage<T>(
  read: (cursor: string | null) => Promise<Page<T>>,
  mostPages: number = MOST_PAGES,
): Promise<T[]> {
  const found: T[] = [];
  let cursor: string | null = null;
  for (let pages = 0; pages < mostPages; pages += 1) {
    const page: Page<T> = await read(cursor);
    found.push(...page.data);
    cursor = page.pagination.next_cursor ?? null;
    if (cursor === null) return found;
  }
  throw new Error(`The list did not end within ${String(mostPages)} pages.`);
}
