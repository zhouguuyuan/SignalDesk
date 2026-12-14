'use client';

import { EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { FactoryEditor, FactoryHeader, FactorySidebar, SceneList } from './FactoryEditor';
import { useContentFactory } from './useContentFactory';
import styles from './feature.module.css';

export default function ContentFactoryPage() {
  const state = useContentFactory();
  const { eventId, detail, plan, loading, error, notice, saving, version, dirty, orientation, setOrientation, variant, setVariant, selected, setSelected, instruction, setInstruction, audioName, uploadingAudio, scenes, scene, preview, bundle, updateScene, uploadAudio, save, renderProject, regenerate, regenerateNarration, refreshArtifacts, load } = state;
  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;
  if (!detail || !plan || !eventId) return <div className="page"><EmptyState title="No content plan yet" body="Complete a research report before the server can generate an editable scene plan." /></div>;
  return <div className={`page ${styles.root}`}>
    <FactoryHeader eventId={eventId} plan={plan} version={version} dirty={dirty} saving={saving} uploadingAudio={uploadingAudio} bundle={bundle} onRender={() => void renderProject()} onSave={() => void save()} />
    {notice && <div role="status" className={notice.includes('Version conflict') || notice.includes('Could not') ? 'conflict-note' : 'connection'} style={{ marginBottom: 15 }}>{notice}</div>}
    <div className={styles.factoryGrid}><SceneList variant={variant} setVariant={setVariant} scenes={scenes} selected={selected} setSelected={setSelected} saving={saving} /><FactoryEditor variant={variant} scene={scene} saving={saving} orientation={orientation} setOrientation={setOrientation} preview={preview} version={version} updateScene={updateScene} refreshArtifacts={refreshArtifacts} /><FactorySidebar detail={detail} scene={scene} instruction={instruction} setInstruction={setInstruction} saving={saving} audioName={audioName} uploadingAudio={uploadingAudio} eventId={eventId} onRegenerate={() => void regenerate()} onNarration={() => void regenerateNarration()} onUploadAudio={uploadAudio} /></div>
  </div>;
}
