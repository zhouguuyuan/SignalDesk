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
  title: 'Production board',
  description: 'Follow each story from topic selection to delivery.',
  contentHeading: 'Event pipeline',
  taskHeading: 'Background tasks',
  eventStages: [
    { key: 'selection', label: 'Awaiting selection / Claimed', states: ['observing', 'candidate', 'notified', 'claimed'] },
    { key: 'research', label: 'Researching', states: ['researching'] },
    { key: 'content', label: 'Producing', states: ['producing'] },
    { key: 'recording', label: 'Ready to record', states: ['ready'] },
    { key: 'published', label: 'Published', states: ['published'] },
  ],
  taskGroups: [
    { key: 'waiting', label: 'Waiting', states: ['queued', 'retry_wait'] },
    { key: 'running', label: 'Running', states: ['running'] },
    { key: 'complete', label: 'Completed', states: ['succeeded'] },
    { key: 'attention', label: 'Needs attention', states: ['failed', 'blocked'] },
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
  if (!stages.some(stage => stage.key === 'unknown')) stages.push({ key: 'unknown', label: 'Other states', states: [] });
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
  else groups.push({ key: 'attention', label: 'Needs attention', states: attentionStates });
  if (!groups.some(group => group.key === 'unknown')) groups.push({ key: 'unknown', label: 'Unknown state', states: [] });
  return groups;
}

export function itemsForGroup<T extends { status: string }>(items: readonly T[], group: BoardDefinition, groups: readonly BoardDefinition[]): T[] {
  if (group.key === 'unknown') {
    const knownStates = new Set(groups.filter(candidate => candidate.key !== 'unknown').flatMap(candidate => candidate.states));
    return items.filter(item => !knownStates.has(item.status));
  }
  return items.filter(item => group.states.includes(item.status));
}
