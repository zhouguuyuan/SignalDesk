import { expect, test } from '@playwright/test';
import { getRadarColumns, radarConfig } from '../src/features/radar/config';
import { getEventStages, getTaskGroups, itemsForGroup, productionConfig, type ProductionConfig } from '../src/features/production/config';

test('雷达可选列配置会改变实际列集合并保留事件与操作边界', () => {
  expect(getRadarColumns({ ...radarConfig, optionalColumns: ['status', 'interest'] as const })).toEqual(['status', 'interest']);
  expect(getRadarColumns({ ...radarConfig, optionalColumns: ['feedback', 'feedback', 'score'] as const })).toEqual(['feedback', 'score']);
});

test('生产阶段与任务组按非默认配置消费，同时保留未知和失败任务', () => {
  const custom: ProductionConfig = {
    ...productionConfig,
    eventStages: [{ key: 'published', label: '交付', states: ['published'] }, { key: 'research', label: '研究', states: ['researching'] }],
    taskGroups: [{ key: 'running', label: '运行', states: ['running'] }],
  };
  expect(getEventStages(custom).map(stage => stage.key)).toEqual(['published', 'research', 'unknown']);
  const groups = getTaskGroups(custom);
  expect(groups.map(group => group.key)).toEqual(['running', 'attention', 'unknown']);
  const jobs = [{ status: 'failed' }, { status: 'mystery' }, { status: 'running' }];
  expect(itemsForGroup(jobs, groups.find(group => group.key === 'attention')!, groups)).toHaveLength(1);
  expect(itemsForGroup(jobs, groups.find(group => group.key === 'unknown')!, groups)).toHaveLength(1);
});
