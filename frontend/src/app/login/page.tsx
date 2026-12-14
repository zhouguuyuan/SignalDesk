'use client';

import { Signal } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '@/lib/api';
import { Button } from '@/components/ui';
import { siteConfig } from '@/config/site';

const USERNAME_PATTERN = /^[a-z0-9][a-z0-9_-]{2,99}$/;

type FormMode = 'login' | 'register';

function safeNextTarget() {
  const next = new URLSearchParams(window.location.search).get('next');
  return next?.startsWith('/') && !next.startsWith('//') && !/[\\\x00-\x20]/.test(next) ? next : '/radar';
}

export default function LoginPage() {
  const router = useRouter();
  const [authOptions, setAuthOptions] = useState<{ login_mode: 'key' | 'account'; registration_enabled: boolean } | null>(null);
  const [formMode, setFormMode] = useState<FormMode>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [passwordConfirmation, setPasswordConfirmation] = useState('');
  const [registrationKey, setRegistrationKey] = useState('');
  const [accessKey, setAccessKey] = useState('');
  const [error, setError] = useState('');
  const [optionsError, setOptionsError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    api.authOptions().then(options => {
      if (!active) return;
      setAuthOptions(options);
      if (options.registration_enabled && new URLSearchParams(window.location.search).get('register') === '1') setFormMode('register');
    }).catch(err => {
      if (active) setOptionsError(err instanceof ApiError ? `Could not load sign-in options; using key sign-in: ${err.message}` : 'Could not load sign-in options; using key sign-in.');
    });
    return () => { active = false; };
  }, []);

  const loginMode = authOptions?.login_mode || 'key';
  const registrationEnabled = authOptions?.registration_enabled === true;

  function goToWorkspace() {
    router.replace(safeNextTarget());
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setLoading(true);
    try {
      if (formMode === 'register') {
        if (!registrationEnabled) throw new ApiError('Registration is not currently open.', 403);
        if (!USERNAME_PATTERN.test(username)) throw new ApiError('Usernames must contain 3–100 lowercase ASCII characters: letters, digits, underscores, or hyphens.', 400);
        if (password.length < 12) throw new ApiError('Passwords must contain at least 12 characters.', 400);
        if (password !== passwordConfirmation) throw new ApiError('The passwords do not match.', 400);
        if (!registrationKey.trim()) throw new ApiError('A registration key is required.', 400);
        if (password === registrationKey) throw new ApiError('The password must differ from the registration key.', 400);
        await api.register(username, password, registrationKey);
      } else if (loginMode === 'account') {
        await api.login(username, password);
      } else {
        await api.enterWithKey(accessKey);
      }
      goToWorkspace();
    } catch (err) { setError(err instanceof ApiError ? err.message : formMode === 'register' ? 'Could not register. Please try again later.' : 'Could not sign in. Please try again later.'); }
    finally { setLoading(false); }
  }

  const isRegister = formMode === 'register';
  const introNote = loginMode === 'account' ? 'Private workspace · Account sign-in' : 'Private workspace · Team-key access';
  return <div className="login-screen"><section className="login-intro"><div className="brand"><span className="brand-mark"><Signal size={19} /></span><span><strong>{siteConfig.name}</strong><small>{siteConfig.tagline}</small></span></div><div className="login-copy"><p className="eyebrow">Signals / Workspace</p><h1>Turn signals into<br />stories worth publishing.</h1><p>Connect discovery, evidence research, and story production in one editorial workspace. Every score retains its coverage; unknowns stay explicit.</p></div><p className="login-note">{introNote}</p></section><section className="login-form-wrap"><form className="login-form" onSubmit={submit}><p className="eyebrow">{isRegister ? 'Join your team' : 'Welcome back'}</p><h1>{isRegister ? 'Create your account' : 'Sign in to your workspace'}</h1><p className="lede">{isRegister ? 'Create an account with your team registration key. The key is never stored in the browser.' : 'Sign in to continue working on your events and content projects.'}</p>{optionsError && <div className="login-note" role="status" aria-live="polite">{optionsError}</div>}{error && <div className="login-error" role="alert">{error}</div>}{isRegister ? <><div className="form-group"><label className="form-label" htmlFor="register-username">Username</label><input id="register-username" className="text-input" type="text" autoComplete="username" required minLength={3} maxLength={100} pattern="[a-z0-9][a-z0-9_-]*" value={username} onChange={(event) => setUsername(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="register-password">Password</label><input id="register-password" className="text-input" type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="password-confirmation">Confirm password</label><input id="password-confirmation" className="text-input" type="password" autoComplete="new-password" required minLength={12} value={passwordConfirmation} onChange={(event) => setPasswordConfirmation(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="registration-key">Registration key</label><input id="registration-key" className="text-input" type="password" autoComplete="off" required value={registrationKey} onChange={(event) => setRegistrationKey(event.target.value)} /></div><Button type="submit" loading={loading}>Create account</Button></> : loginMode === 'account' ? <><div className="form-group"><label className="form-label" htmlFor="username">Username</label><input id="username" className="text-input" type="text" autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="password">Password</label><input id="password" className="text-input" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></div><Button type="submit" loading={loading}>Sign in to your workspace</Button></> : <><div className="form-group"><label className="form-label" htmlFor="access-key">Access key</label><input id="access-key" className="text-input" type="password" autoComplete="current-password" required value={accessKey} onChange={(event) => setAccessKey(event.target.value)} /></div><Button type="submit" loading={loading}>Open workspace</Button></>}{registrationEnabled && <button type="button" className="button button-ghost" style={{ marginTop: 12, width: '100%' }} onClick={() => { setError(''); setFormMode(isRegister ? 'login' : 'register'); }}>{isRegister ? 'Back to sign-in' : 'Create an account with a registration key'}</button>}</form></section></div>;
}
