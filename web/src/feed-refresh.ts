const MAX_FEEDS_PER_REQUEST = 3;

type FeedReport = {company: string; provider: string; error?: string; selected?: number};
type RefreshResult = {added: number; existing: number; reports: FeedReport[]};
export type RefreshSummary = {added: number; existing: number; failures: number; notes: string[]};
export type RefreshRequest = (body: object) => Promise<RefreshResult>;

export function feedBatches(feeds: string[]) {
  const unique = [...new Set(feeds)];
  const batches: string[][] = [];
  for (let index = 0; index < unique.length; index += MAX_FEEDS_PER_REQUEST) {
    batches.push(unique.slice(index, index + MAX_FEEDS_PER_REQUEST));
  }
  return batches;
}

export function summarizeRefresh(result: RefreshResult): RefreshSummary {
  return {
    added: result.added,
    existing: result.existing,
    failures: result.reports.filter(report => report.error).length,
    notes: result.reports.map(report => report.error
      ? `${report.company}: ${report.error}`
      : `${report.company}: ${report.selected} matching vacancies`),
  };
}

export async function refreshFeeds(
  feeds: string[], send: RefreshRequest, progress: (checked: number, total: number) => void,
): Promise<RefreshSummary> {
  const batches = feedBatches(feeds);
  const total = batches.reduce((count, batch) => count + batch.length, 0);
  const summary: RefreshSummary = {added: 0, existing: 0, failures: 0, notes: []};
  let checked = 0;
  for (const batch of batches) {
    try {
      const result = summarizeRefresh(await send({feeds: batch}));
      summary.added += result.added;
      summary.existing += result.existing;
      summary.failures += result.failures;
      summary.notes.push(...result.notes);
    } catch(error) {
      if (typeof error === 'object' && error !== null && 'status' in error && error.status === 401) throw error;
      summary.failures += batch.length;
      const message = error instanceof Error ? error.message : 'Refresh request failed.';
      summary.notes.push(...batch.map(feed => `${feed}: ${message}`));
    }
    checked += batch.length;
    progress(checked, total);
  }
  return summary;
}
