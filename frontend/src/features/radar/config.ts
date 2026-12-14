export type RadarColumn = 'interest' | 'score' | 'status' | 'feedback';

export type RadarConfig = {
  title: string;
  description: string;
  optionalColumns: readonly RadarColumn[];
  showTags: boolean;
  showSelectionReason: boolean;
};

export const radarConfig = {
  title: 'Trend radar',
  description: 'Discover events worth following and bring promising stories into production.',
  optionalColumns: ['interest', 'score', 'status', 'feedback'],
  showTags: true,
  showSelectionReason: true,
} satisfies RadarConfig;

export function getRadarColumns(config: RadarConfig = radarConfig): RadarColumn[] {
  return config.optionalColumns.filter((column, index, columns) => columns.indexOf(column) === index);
}
