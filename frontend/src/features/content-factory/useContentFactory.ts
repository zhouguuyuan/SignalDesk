'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import type { ContentPlan, EventDetail, Scene } from '@/lib/types';

export function useContentFactory() {
  const { id: projectId } = useParams<{ id: string }>();
  const search = useSearchParams();
  const eventId = search.get('event');
  const [detail, setDetail] = useState<EventDetail | null>(null);
  const [plan, setPlan] = useState<ContentPlan | null>(null);
  const [variant, setVariant] = useState<'60s' | '90s' | '5min'>('90s');
  const [selected, setSelected] = useState('');
  const [instruction, setInstruction] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const [version, setVersion] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [orientation, setOrientation] = useState<'landscape' | 'portrait'>('landscape');
  const [audioMediaId, setAudioMediaId] = useState('');
  const [audioName, setAudioName] = useState('');
  const [uploadingAudio, setUploadingAudio] = useState(false);
  const operationRef = useRef(false);

  const load = useCallback(async () => {
    if (!eventId) { setError('缺少事件 ID，无法读取内容项目。'); setLoading(false); return; }
    try {
      const next = await api.event(eventId);
      setDetail(next); setPlan(next.plan || null); setDirty(false); setVersion(next.project?.current_version || 0); setError('');
    } catch (err) { setError(err instanceof ApiError ? err.message : '读取内容项目失败。'); }
    finally { setLoading(false); }
  }, [eventId]);

  useEffect(() => { load(); }, [load]);
  const scenes = useMemo(() => plan?.variants?.[variant]?.scenes || [], [plan, variant]);
  useEffect(() => { if (scenes.length && !scenes.some(scene => scene.id === selected)) setSelected(scenes[0].id); }, [scenes, selected]);
  const scene = scenes.find(item => item.id === selected) || scenes[0];
  const preview = !dirty && detail?.project?.current_version === version && variant === '90s' ? detail?.artifacts?.find(item => !item.stale && item.kind === `preview_${orientation}:${scenes.findIndex(item => item.id === scene?.id) + 1}`) : undefined;
  const bundle = !dirty && detail?.project?.current_version === version ? detail?.artifacts?.find(item => !item.stale && item.kind === 'bundle') : undefined;

  function updateScene(field: keyof Scene, value: string) {
    if (saving || !plan || !scene) return;
    setDirty(true);
    setPlan({ ...plan, variants: { ...plan.variants, [variant]: { ...plan.variants[variant], scenes: plan.variants[variant].scenes.map(item => item.id === scene.id ? { ...item, [field]: field === 'duration_seconds' ? Number(value) : value } : item) } } });
  }

  async function uploadAudio(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file || !eventId || saving) return;
    setUploadingAudio(true); setNotice('');
    try { const media = await api.uploadMedia(eventId, file); setAudioMediaId(media.id); setAudioName(file.name); setNotice(`已上传音频「${file.name}」，下次渲染将传给视频合成插件。`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : '上传音频失败。'); }
    finally { setUploadingAudio(false); event.target.value = ''; }
  }

  function beginOperation() { if (operationRef.current) return false; operationRef.current = true; setSaving(true); return true; }
  function endOperation() { operationRef.current = false; setSaving(false); }

  async function persistPlan(): Promise<number | null> {
    if (!plan) return null;
    setNotice('');
    try { const data = await api.savePlan(projectId, version, plan); setVersion(data.version); setPlan(data.plan); setDirty(false); setNotice(`已保存版本 ${data.version}`); return data.version; }
    catch (err) { if (err instanceof ApiError && err.status === 409) setNotice('版本冲突：项目已被其他人更新，请刷新后合并变更。'); else setNotice(err instanceof ApiError ? err.message : '保存失败。'); return null; }
  }

  async function save() { if (!plan || !beginOperation()) return; try { await persistPlan(); } finally { endOperation(); } }
  async function runProjectAction(action: (savedVersion: number) => Promise<void>, failureMessage: string) {
    if (!plan || !scene || !beginOperation()) return;
    try { const savedVersion = dirty ? await persistPlan() : version; if (savedVersion == null) return; await action(savedVersion); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : failureMessage); }
    finally { endOperation(); }
  }
  async function regenerate() { await runProjectAction(async savedVersion => { await api.regenerate(projectId, { expected_version: savedVersion, variant, scene_id: scene.id, instruction }); setNotice('已提交单段重生任务，完成后请刷新查看。'); setInstruction(''); }, '提交重生失败。'); }
  async function renderProject() { await runProjectAction(async savedVersion => { const result = await api.render(projectId, savedVersion, audioMediaId ? { audio_media_id: audioMediaId } : {}); await load(); setNotice(result.version ? `已提交版本 ${result.version} 的渲染任务，已刷新当前版本。` : '已提交渲染任务，已刷新当前版本；完成后可在事件详情下载文件。'); }, '提交渲染失败。'); }
  async function regenerateNarration() { await runProjectAction(async savedVersion => { await api.narration(projectId, { expected_version: savedVersion, variant, scene_id: scene.id, instruction }); setNotice('已提交独立口播任务，不会改动 PPT 画面；完成后请刷新查看。'); setInstruction(''); }, '提交口播任务失败。'); }
  async function refreshArtifacts() { if (dirty) { setNotice('请先保存本地修改，再刷新计划和产物。'); return; } await load(); }

  return { projectId, eventId, detail, plan, setPlan, variant, setVariant, selected, setSelected, instruction, setInstruction, loading, error, notice, saving, version, dirty, orientation, setOrientation, audioName, uploadingAudio, scenes, scene, preview, bundle, load, updateScene, uploadAudio, save, regenerate, renderProject, regenerateNarration, refreshArtifacts };
}
