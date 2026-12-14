'use client';

import { useEffect, useMemo, useState, type ChangeEvent } from 'react';
import { CheckCircle2, FileAudio, UploadCloud } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import { Button, Panel } from './ui';

type AlignmentJob = {
  id: string;
  kind: string;
  status: string;
  error?: string | null;
  created_at?: string;
  updated_at?: string;
};

type MediaUploadProps = {
  eventId: string;
  jobs?: AlignmentJob[];
  onRefresh?: () => Promise<void>;
};

type UploadedMedia = { id: string; size: number };

const MAX_MEDIA_SIZE = 500 * 1024 * 1024;
const ACCEPTED_MEDIA = '.mp4,.mov,.webm,.mp3,.wav,.m4a,.ogg';

function latestJob(jobs: AlignmentJob[]) {
  return [...jobs]
    .filter((job) => job.kind === 'align')
    .sort((a, b) => (b.updated_at || b.created_at || '').localeCompare(a.updated_at || a.created_at || ''))[0];
}

function formatSize(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.round(size / 1024)} KiB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MiB`;
}

export function MediaUpload({ eventId, jobs = [], onRefresh }: MediaUploadProps) {
  const existingJob = useMemo(() => latestJob(jobs), [jobs]);
  const [file, setFile] = useState<File | null>(null);
  const [media, setMedia] = useState<UploadedMedia | null>(null);
  const [uploading, setUploading] = useState(false);
  const [aligning, setAligning] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [alignError, setAlignError] = useState('');
  const [jobId, setJobId] = useState('');
  const [localStatus, setLocalStatus] = useState('');
  const [hasPendingFile, setHasPendingFile] = useState(false);

  const currentJob = jobId
    ? jobs.find((job) => job.id === jobId)
    : (media || hasPendingFile ? undefined : existingJob);
  const status = currentJob?.status || localStatus;
  const statusError = alignError || currentJob?.error;
  const isAsrComplete = status === 'success' || status === 'succeeded';
  const hasStatusPanel = Boolean(media || status || statusError);

  useEffect(() => {
    if (!jobId && !hasPendingFile && existingJob) setLocalStatus(existingJob.status);
  }, [existingJob, hasPendingFile, jobId]);

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const nextFile = event.target.files?.[0] || null;
    setFile(nextFile);
    setMedia(null);
    setJobId('');
    setLocalStatus('');
    setHasPendingFile(true);
    setUploadError('');
    setAlignError('');
  }

  async function upload() {
    if (!file) return;
    if (file.size > MAX_MEDIA_SIZE) {
      setUploadError('Recording files must not exceed 500 MiB.');
      return;
    }
    setUploading(true);
    setUploadError('');
    setAlignError('');
    try {
      const uploaded = await api.uploadMedia(eventId, file);
      setMedia({ id: uploaded.id, size: uploaded.size });
      setLocalStatus('');
    } catch (error) {
      setUploadError(error instanceof ApiError ? error.message : 'Could not upload the recording. Please try again.');
    } finally {
      setUploading(false);
    }
  }

  async function submitAlignment() {
    const retryableJob = currentJob && ['blocked', 'failed'].includes(currentJob.status) ? currentJob : undefined;
    if (!media && !retryableJob) return;
    setAligning(true);
    setAlignError('');
    try {
      if (retryableJob) {
        await api.retryJob(retryableJob.id);
        setJobId(retryableJob.id);
        setLocalStatus('queued');
      } else if (media) {
        const result = await api.alignMedia(media.id);
        setJobId(result.job_id);
        setLocalStatus(result.status);
      }
      await onRefresh?.();
    } catch (error) {
      setAlignError(error instanceof ApiError ? error.message : 'Could not submit alignment. Please try again.');
    } finally {
      setAligning(false);
    }
  }

  return <Panel title="Recording and alignment">
    <div style={{ display: 'grid', gap: 12 }}>
      <p className="stat-note" style={{ margin: 0 }}>Complete the content plan, upload a recording, then explicitly submit alignment. A successful upload does not mean ASR is complete.</p>
      <label htmlFor="recording-file" style={{ display: 'grid', gap: 6 }}>
        <span style={{ fontSize: 12, fontWeight: 600 }}>Recording file</span>
        <input id="recording-file" type="file" accept={ACCEPTED_MEDIA} onChange={onFileChange} disabled={uploading || aligning} />
      </label>
      {file && !media && <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--muted)', fontSize: 12 }}><FileAudio size={15} />{file.name} · {formatSize(file.size)}</div>}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Button variant="secondary" loading={uploading} disabled={uploading || !file || Boolean(media)} onClick={upload}><UploadCloud size={14} />Upload recording</Button>
        <Button loading={aligning} disabled={aligning || uploading || (!media && !currentJob) || ['queued', 'running', 'retry_wait', 'success', 'succeeded'].includes(status)} onClick={submitAlignment}>{status === 'blocked' || status === 'failed' ? 'Retry alignment' : 'Submit alignment'}</Button>
      </div>
      {uploadError && <p role="alert" style={{ color: 'var(--red)', margin: 0, fontSize: 12 }}>Upload failed: {uploadError}</p>}
      {hasStatusPanel && <div style={{ display: 'grid', gap: 5, padding: '10px 12px', border: '1px solid var(--line)', borderRadius: 8 }}>
        {media ? <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12 }}><CheckCircle2 size={15} color="var(--green)" />Recording uploaded · {formatSize(media.size)}<span style={{ color: 'var(--muted)' }}>({isAsrComplete ? 'ASR complete' : 'ASR not yet complete'})</span></div> : <div style={{ fontSize: 12, color: 'var(--muted)' }}>An alignment task already exists. Select a recording file again to replace it.</div>}
        {status ? <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}><span>Alignment task</span><strong>{status === 'blocked' ? 'Configure before retrying' : status === 'failed' ? 'Alignment failed' : status === 'success' || status === 'succeeded' ? 'ASR complete' : status === 'queued' ? 'Queued' : status === 'running' ? 'Running' : status === 'retry_wait' ? 'Waiting to retry' : status}</strong></div> : <p className="stat-note" style={{ margin: 0 }}>Alignment has not been submitted.</p>}
        {statusError && <p role="alert" style={{ color: 'var(--red)', margin: 0, fontSize: 12 }}>Alignment error: {statusError}</p>}
      </div>}
    </div>
  </Panel>;
}
