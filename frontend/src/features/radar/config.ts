export type RadarColumn = 'interest' | 'score' | 'status' | 'feedback';

export type RadarConfig = {
  title: string;
  description: string;
  optionalColumns: readonly RadarColumn[];
  showTags: boolean;
  showSelectionReason: boolean;
};

export const radarConfig = {
  title: '趋势雷达',
  description: '发现值得跟进的事件，把好选题送进生产流程。',
  optionalColumns: ['interest', 'score', 'status', 'feedback'],
  showTags: true,
  showSelectionReason: true,
} satisfies RadarConfig;

export function getRadarColumns(config: RadarConfig = radarConfig): RadarColumn[] {
  return config.optionalColumns.filter((column, index, columns) => columns.indexOf(column) === index);
}
