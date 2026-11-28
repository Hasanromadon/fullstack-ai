export function formatMs(ms?: number | null): string {
  if (ms === undefined || ms === null) return '-';
  if (ms < 1) return '<1 ms';
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  return `${Math.round(ms)} ms`;
}

export function formatPercent(rate?: number | null): string {
  if (rate === undefined || rate === null) return '0%';
  return `${(rate * 100).toFixed(0)}%`;
}

export function formatScore(score?: number | null): string {
  if (score === undefined || score === null) return '-';
  return (score * 100).toFixed(1);
}

export function truncateText(text: string, maxLength: number = 100): string {
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength)}...`;
}
