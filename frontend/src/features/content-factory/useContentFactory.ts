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
    if (!eventId) { setError('Missing event ID; cannot load the content project.'); setLoading(false); return; }
    try {
      const next = await api.event(eventId);
      setDetail(next); setPlan(next.plan || null); setDirty(false); setVersion(next.project?.current_version || 0); setError('');
    } catch (err) { setError(err instanceof ApiError ? err.message : 'Could not load the content project.'); }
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
    try { const media = await api.uploadMedia(eventId, file); setAudioMediaId(media.id); setAudioName(file.name); setNotice(`Uploaded audio ${file.name}; it will be passed to the video plugin on the next render.`); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : 'Could not upload audio.'); }
    finally { setUploadingAudio(false); event.target.value = ''; }
  }

  function beginOperation() { if (operationRef.current) return false; operationRef.current = true; setSaving(true); return true; }
  function endOperation() { operationRef.current = false; setSaving(false); }

  async function persistPlan(): Promise<number | null> {
    if (!plan) return null;
    setNotice('');
    try { const data = await api.savePlan(projectId, version, plan); setVersion(data.version); setPlan(data.plan); setDirty(false); setNotice(`Saved version ${data.version}`); return data.version; }
    catch (err) { if (err instanceof ApiError && err.status === 409) setNotice('Version conflict: someone else updated the project. Refresh and merge your changes.'); else setNotice(err instanceof ApiError ? err.message : 'Could not save.'); return null; }
  }

  async function save() { if (!plan || !beginOperation()) return; try { await persistPlan(); } finally { endOperation(); } }
  async function runProjectAction(action: (savedVersion: number) => Promise<void>, failureMessage: string) {
    if (!plan || !scene || !beginOperation()) return;
    try { const savedVersion = dirty ? await persistPlan() : version; if (savedVersion == null) return; await action(savedVersion); }
    catch (err) { setNotice(err instanceof ApiError ? err.message : failureMessage); }
    finally { endOperation(); }
  }
  async function regenerate() { await runProjectAction(async savedVersion => { await api.regenerate(projectId, { expected_version: savedVersion, variant, scene_id: scene.id, instruction }); setNotice('Scene regeneration queued. Refresh when it completes.'); setInstruction(''); }, 'Could not submit regeneration.'); }
  async function renderProject() { await runProjectAction(async savedVersion => { const result = await api.render(projectId, savedVersion, audioMediaId ? { audio_media_id: audioMediaId } : {}); await load(); setNotice(result.version ? `Rendering queued for version ${result.version}; the current version has been refreshed.` : 'Rendering queued and the current version refreshed. Download files from event details when it completes.'); }, 'Could not submit rendering.'); }
  async function regenerateNarration() { await runProjectAction(async savedVersion => { await api.narration(projectId, { expected_version: savedVersion, variant, scene_id: scene.id, instruction }); setNotice('Separate narration task queued without changing slide visuals. Refresh when it completes.'); setInstruction(''); }, 'Could not submit the narration task.'); }
  async function refreshArtifacts() { if (dirty) { setNotice('Save local changes before refreshing the plan and artifacts.'); return; } await load(); }

  return { projectId, eventId, detail, plan, setPlan, variant, setVariant, selected, setSelected, instruction, setInstruction, loading, error, notice, saving, version, dirty, orientation, setOrientation, audioName, uploadingAudio, scenes, scene, preview, bundle, load, updateScene, uploadAudio, save, regenerate, renderProject, regenerateNarration, refreshArtifacts };
}
