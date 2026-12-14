import { expect, test } from '@playwright/test';
import { getRadarColumns, radarConfig } from '../src/features/radar/config';
import { getEventStages, getTaskGroups, itemsForGroup, productionConfig, type ProductionConfig } from '../src/features/production/config';

test('Optional radar columns change the rendered set while keeping the Event and Actions columns', () => {
  expect(getRadarColumns({ ...radarConfig, optionalColumns: ['status', 'interest'] as const })).toEqual(['status', 'interest']);
  expect(getRadarColumns({ ...radarConfig, optionalColumns: ['feedback', 'feedback', 'score'] as const })).toEqual(['feedback', 'score']);
});

test('Custom production stages and task groups are consumed while unknown and failed tasks stay visible', () => {
  const custom: ProductionConfig = {
    ...productionConfig,
    eventStages: [{ key: 'published', label: 'Delivered', states: ['published'] }, { key: 'research', label: 'Research', states: ['researching'] }],
    taskGroups: [{ key: 'running', label: 'Running', states: ['running'] }],
  };
  expect(getEventStages(custom).map(stage => stage.key)).toEqual(['published', 'research', 'unknown']);
  const groups = getTaskGroups(custom);
  expect(groups.map(group => group.key)).toEqual(['running', 'attention', 'unknown']);
  const jobs = [{ status: 'failed' }, { status: 'mystery' }, { status: 'running' }];
  expect(itemsForGroup(jobs, groups.find(group => group.key === 'attention')!, groups)).toHaveLength(1);
  expect(itemsForGroup(jobs, groups.find(group => group.key === 'unknown')!, groups)).toHaveLength(1);
});
