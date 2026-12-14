'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from '@/lib/api';
import type { ModelRoute, PipelineCatalog, PipelineConfig, PipelineConfigResponse, PipelineGraph, PipelineGraphNode, PluginAdapter, Source, User } from '@/lib/types';
import { fallbackRoute } from './config';

type SourceDraft = Parameters<typeof api.createSource>[0];
const newSource = (): SourceDraft => ({ name: '', url: '', kind: 'rss', official: false, allow_http: false, interval_seconds: 900 });
const parseTerms = (value: string) => value.split(',').map(item => item.trim()).filter(Boolean);
const routeWithDefaults = (route?: ModelRoute): ModelRoute => ({ ...fallbackRoute, ...route });
function matchingPreset(presets: PipelineConfigResponse['presets'], route: ModelRoute) {
  return presets.find(item => (item.route.provider ?? 'openai_compatible') === (route.provider ?? 'openai_compatible') && item.route.model === route.model && (item.route.base_url || '') === (route.base_url || ''))?.id || 'custom';
}

export function useWorkflow() {
  const [config, setConfig] = useState<PipelineConfig | null>(null);
  const [catalog, setCatalog] = useState<PipelineCatalog | null>(null);
  const [secrets, setSecrets] = useState<Record<string, boolean>>({});
  const [presets, setPresets] = useState<PipelineConfigResponse['presets']>([]);
  const [presetChoice, setPresetChoice] = useState('custom');
  const [adapters, setAdapters] = useState<PluginAdapter[]>([]);
  const [initialized, setInitialized] = useState(false);
  const [graph, setGraph] = useState<PipelineGraph | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [topicDrafts, setTopicDrafts] = useState({ include: '', exclude: '', tags: '' });
  const [sourceDraft, setSourceDraft] = useState<SourceDraft>(newSource);
  const [sourceBusy, setSourceBusy] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [secretInputs, setSecretInputs] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<PipelineGraphNode | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const busy = useRef(false);
  const requestVersion = useRef(0);
  const isAdmin = user?.role === 'admin';
  const editable = isAdmin && !saving && !sourceBusy && !loading;

  function syncTopicDrafts(topic: PipelineConfig['topic']) {
    setTopicDrafts({ include: topic.include.join(', '), exclude: topic.exclude.join(', '), tags: topic.tags.join(', ') });
  }
  const load = useCallback(async () => {
    if (busy.current) return;
    const version = ++requestVersion.current;
    setLoading(true);
    try {
      const [pipeline, nextGraph, sourceData, me, pluginData, nextCatalog] = await Promise.all([
        api.pipelineConfig(), api.pipelineGraph(), api.sources(), api.me(), api.plugins(), api.pipelineCatalog(),
      ]);
      if (version !== requestVersion.current) return;
      setConfig(pipeline.config); syncTopicDrafts(pipeline.config.topic);
      setSecrets(pipeline.secrets || {}); setPresets(pipeline.presets || []);
      setAdapters(pluginData.adapters || []); setCatalog(nextCatalog);
      setPresetChoice(matchingPreset(pipeline.presets || [], pipeline.config.default_route));
      setInitialized(pipeline.initialized); setGraph(nextGraph); setSources(sourceData.items || []);
      setUser(me); setSecretInputs({}); setError('');
    } catch (err) {
      if (version === requestVersion.current) setError(err instanceof ApiError ? err.message : 'Could not load workflow configuration.');
    } finally { if (version === requestVersion.current) setLoading(false); }
  }, []);
  useEffect(() => { void load(); return () => { requestVersion.current++; }; }, [load]);

  const currentRoute = useMemo(() => routeWithDefaults(config?.default_route), [config]);
  function updateConfig(patch: Partial<PipelineConfig>) {
    if (!editable || busy.current) return;
    setConfig(current => current ? { ...current, ...patch } : current);
  }
  function updateRoute(patch: Partial<ModelRoute>) {
    const next = { ...currentRoute, ...patch };
    if (('model' in patch || 'base_url' in patch) && !('input_price' in patch) && !('output_price' in patch)) {
      next.input_price = null; next.output_price = null;
    }
    updateConfig({ default_route: next });
  }
  function updateAdvancedRoute(name: string, patch: Partial<ModelRoute>) {
    if (!config) return;
    const route = { ...config.routes[name], ...patch };
    if (('model' in patch || 'base_url' in patch) && !('input_price' in patch) && !('output_price' in patch)) {
      route.input_price = null; route.output_price = null;
    }
    updateConfig({ routes: { ...config.routes, [name]: route } });
  }
  function updateSecret(ref: string, value: string) {
    if (editable && !busy.current) setSecretInputs(current => ({ ...current, [ref]: value }));
  }
  function toggleStage(stage: keyof PipelineConfig['stages']) {
    if (config) updateConfig({ stages: { ...config.stages, [stage]: !config.stages[stage] } });
  }
  function updateTopic(patch: Partial<PipelineConfig['topic']>) {
    if (config) updateConfig({ topic: { ...config.topic, ...patch } });
  }
  function commitTopicTerms(name: 'include' | 'exclude' | 'tags', value: string) {
    if (!editable || busy.current) return;
    setTopicDrafts(current => ({ ...current, [name]: value })); updateTopic({ [name]: parseTerms(value) });
  }
  function applyTopicPreset(id: string) {
    const preset = catalog?.topic_presets.find(item => item.id === id);
    if (!preset || !editable || busy.current) return;
    const topic = structuredClone(preset.topic);
    updateConfig({ topic }); syncTopicDrafts(topic);
    setNotice(`Applied topic preset ${preset.name}; save to activate it. No models or budgets were changed, and no collection was triggered.`);
  }
  function updatePrompt(name: string, value: string) {
    if (config) updateConfig({ prompts: { ...config.prompts, [name]: value } });
  }
  function updatePlugin(name: 'ppt' | 'narration' | 'tts', value: string) {
    if (config) updateConfig({ plugins: { ...config.plugins, [name]: value } });
  }
  async function save() {
    if (!config || !editable || busy.current) return;
    busy.current = true; setSaving(true); setNotice('');
    try {
      const configToSave = { ...config, topic: { ...config.topic, include: parseTerms(topicDrafts.include), exclude: parseTerms(topicDrafts.exclude), tags: parseTerms(topicDrafts.tags) } };
      const refs = ['default', currentRoute.key_ref, ...Object.values(config.routes).map(route => route.key_ref)];
      const data = await api.updatePipelineConfig({
        config: configToSave, expected_revision: config.revision,
        secrets: Object.fromEntries([...new Set(refs.filter((ref): ref is string => Boolean(ref)))].map(ref => [ref, secretInputs[ref] ?? ''])),
      });
      setConfig(data.config); syncTopicDrafts(data.config.topic); setSecrets(data.secrets || {});
      setInitialized(data.initialized); setSecretInputs({});
      setNotice('Workflow configuration saved; key inputs cleared.');
      try { setGraph(await api.pipelineGraph()); }
      catch { setNotice('Configuration saved, but pipeline status could not be refreshed. Select Refresh to try again.'); }
    } catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not save workflow configuration.'); }
    finally { busy.current = false; setSaving(false); }
  }
  async function testConnection(task: 'research' | 'content_plan') {
    if (testing || saving) return;
    setTesting(task); setNotice('');
    try {
      const result = await api.testPipelineConnection(task);
      setNotice(result.ok ? `${task === 'research' ? 'Research' : 'Content plan'} connection succeeded: ${result.models?.join(', ') || 'the server model catalog responded'}.` : result.message);
    } catch (err) { setNotice(err instanceof ApiError ? err.message : 'Connection test failed.'); }
    finally { setTesting(''); }
  }
  function selectPreset(id: string) {
    if (!editable || busy.current) return;
    setPresetChoice(id);
    const preset = presets.find(item => item.id === id);
    if (id === 'custom') {
      updateRoute({ provider: 'openai_compatible', model: '', base_url: '', input_price: null, output_price: null, json_schema: false, thinking: false });
    } else if (preset) updateRoute(routeWithDefaults(preset.route));
    else if (id === 'deepseek') updateRoute(fallbackRoute);
  }
  async function createCustomSource(event: FormEvent) {
    event.preventDefault();
    if (!editable || busy.current || !sourceDraft.name.trim() || !sourceDraft.url.trim()) return;
    busy.current = true; setSourceBusy(true); setNotice('');
    try {
      const source = await api.createSource({ ...sourceDraft, name: sourceDraft.name.trim(), url: sourceDraft.url.trim(), official: false });
      setSources(current => [...current, source]); setSourceDraft(newSource()); setNotice(`Added source ${source.name}.`);
    } catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not add the source.'); }
    finally { busy.current = false; setSourceBusy(false); }
  }
  return {
    config, catalog, secrets, presets, presetChoice, adapters, initialized, graph, sources, topicDrafts,
    sourceDraft, sourceBusy, secretInputs, selected, loading, saving, testing, notice, error, isAdmin, editable,
    currentRoute, load, setSelected, setSourceDraft, setTopicDrafts, updateConfig, updateRoute, updateAdvancedRoute,
    updateSecret, toggleStage, updateTopic, commitTopicTerms, applyTopicPreset, updatePrompt, updatePlugin,
    save, testConnection, selectPreset, createCustomSource,
  };
}

export type WorkflowEditor = ReturnType<typeof useWorkflow> & { config: PipelineConfig; graph: PipelineGraph; catalog: PipelineCatalog };
