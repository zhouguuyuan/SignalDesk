'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { Bell, ExternalLink } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import { EmptyState, ErrorState, LoadingBlock, Panel } from '@/components/ui';

export default function NotificationsPage() {
  const [webUrl, setWebUrl] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try {
      const settings = await api.settings();
      setWebUrl(settings.providers?.ntfy?.web_url || '');
      setError('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load notification settings.');
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  if (loading) return <div className="page"><LoadingBlock /></div>;
  if (error) return <div className="page"><ErrorState message={error} onRetry={load} /></div>;

  return <div className="page">
    <header className="page-header"><div><p className="eyebrow">Workspace / Notifications</p><h1>Team notifications</h1><p className="lede">Discover new candidates every 150 minutes. Notifications invite review; research and asset production start only after someone confirms production and claims the story.</p></div></header>
    <Panel title="Key-only notification center" action={<Bell size={18} />}>
      {webUrl ? <><p>Sign in to the notification center and workspace separately with your team key; no username is needed. Subscribe to <strong>signaldesk</strong> and enable “Background notifications” in settings.</p><a className="button button-primary" href={webUrl} target="_blank" rel="noreferrer">Open notification center <ExternalLink size={15} /></a></> : <EmptyState title="Notification URL not configured" body="Ask an administrator to configure the non-secret SIGNALDESK_NTFY_PUBLIC_URL. Never enter a publishing token or private network address in the browser." />}
    </Panel>
    <Panel title="Android devices">
      <ol><li>Open the notification center in a Web Push-capable browser such as Chrome and enter your team key.</li><li>Subscribe to signaldesk, enable background notifications, and allow notifications in the system prompt. Use the browser menu to install the app or add it to your home screen.</li><li>Check that system settings allow notifications for this site or app. Close the page and verify lock-screen delivery with a clearly labeled test notification.</li></ol>
    </Panel>
    <Panel title="iPhone / iPad">
      <ol><li>Requires iOS/iPadOS 16.4 or later. Open the notification center in Safari and choose “Add to Home Screen” from the share menu.</li><li>Open the PWA from its home-screen icon and enter the team key if prompted. Subscribe to signaldesk, enable background notifications in the PWA, and allow system notifications.</li><li>An ordinary Safari tab does not guarantee background delivery. Test an actual notification with the screen locked and check Focus mode, notification permissions, and connectivity.</li></ol>
    </Panel>
    <Panel title="Permissions and delivery boundaries">
      <p>Background pushes are relayed by the browser vendor with encrypted notification content. Successful HTTP submission does not establish delivery to a phone. Each device grants browser permission independently; the workspace cannot enable it remotely.</p>
      <p>Signing out or session expiry does not automatically revoke an existing device push subscription. Before retiring a device, disable background notifications or unsubscribe in the notification center; revoke site notification permission in system settings if needed. Reading messages or renewing a subscription after session expiry requires the key again. Subscriptions may also expire after prolonged inactivity.</p>
      <p>Free collection, deduplication, scoring, and candidate notifications run automatically. Research, storyboards, and landscape/portrait slides in three durations are generated after a person claims the story. The team verifies and publishes the assets manually.</p>
      <Link className="button button-secondary" href="/production">View production progress</Link>
    </Panel>
  </div>;
}
