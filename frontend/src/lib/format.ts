export function formatDate(value?: string | null, withTime = false) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return '—';
  return new Intl.DateTimeFormat('en-US', withTime ? { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' } : { month: 'short', day: 'numeric' }).format(date);
}

export function formatScore(value: number | null | undefined) { return value == null ? 'Not scored' : `${Math.round(value)} points`; }
export function formatPercent(value: number | null | undefined, digits = 0) { return value == null ? '—' : `${(value * 100).toFixed(digits)}%`; }
export function formatBytes(value?: number) { if (value == null) return '—'; if (value < 1024) return `${value} B`; if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`; return `${(value / 1024 / 1024).toFixed(1)} MB`; }
export function scoreTone(value: number | null | undefined) { if (value == null) return 'neutral'; if (value >= 85) return 'high'; if (value >= 70) return 'medium'; if (value >= 50) return 'low'; return 'neutral'; }
