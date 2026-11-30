export type BoardDefinition = { key: string; label: string; states: readonly string[] };

export type ProductionConfig = {
  title: string;
  description: string;
  contentHeading: string;
  taskHeading: string;
  eventStages: readonly BoardDefinition[];
  taskGroups: readonly BoardDefinition[];
};

export const productionConfig = {
  title: '生产看板',
  description: '从选题到交付，跟进每条内容的制作进度。',
  contentHeading: '事件生产线',
  taskHeading: '后台任务',
  eventStages: [
    { key: 'selection', label: '待选题 / 已认领', states: ['observing', 'candidate', 'notified', 'claimed'] },
    { key: 'research', label: '研究中', states: ['researching'] },
    { key: 'content', label: '制作中', states: ['producing'] },
    { key: 'recording', label: '待录制', states: ['ready'] },
    { key: 'published', label: '已发布', states: ['published'] },
  ],
  taskGroups: [
    { key: 'waiting', label: '等待执行', states: ['queued', 'retry_wait'] },
    { key: 'running', label: '执行中', states: ['running'] },
    { key: 'complete', label: '已完成', states: ['succeeded'] },
    { key: 'attention', label: '需要处理', states: ['failed', 'blocked'] },
  ],
} satisfies ProductionConfig;

function uniqueDefinitions(definitions: readonly BoardDefinition[]): BoardDefinition[] {
  const seen = new Set<string>();
  return definitions.map(definition => ({
    ...definition,
    states: definition.states.filter(state => {
      if (seen.has(state)) return false;
      seen.add(state);
      return true;
    }),
  }));
}

export function getEventStages(config: ProductionConfig = productionConfig): BoardDefinition[] {
  const stages = uniqueDefinitions(config.eventStages);
  if (!stages.some(stage => stage.key === 'unknown')) stages.push({ key: 'unknown', label: '其他状态', states: [] });
  return stages;
}

export function getTaskGroups(config: ProductionConfig = productionConfig): BoardDefinition[] {
  const groups = uniqueDefinitions(config.taskGroups);
  const attentionStates = ['failed', 'blocked'];
  const attention = groups.find(group => group.key === 'attention');
  groups.forEach(group => {
    if (group.key !== 'attention') group.states = group.states.filter(state => !attentionStates.includes(state));
  });
  if (attention) attention.states = [...new Set([...attention.states, ...attentionStates])];
  else groups.push({ key: 'attention', label: '需要处理', states: attentionStates });
  if (!groups.some(group => group.key === 'unknown')) groups.push({ key: 'unknown', label: '未知状态', states: [] });
  return groups;
}

export function itemsForGroup<T extends { status: string }>(items: readonly T[], group: BoardDefinition, groups: readonly BoardDefinition[]): T[] {
  if (group.key === 'unknown') {
    const knownStates = new Set(groups.filter(candidate => candidate.key !== 'unknown').flatMap(candidate => candidate.states));
    return items.filter(item => !knownStates.has(item.status));
  }
  return items.filter(item => group.states.includes(item.status));
}
