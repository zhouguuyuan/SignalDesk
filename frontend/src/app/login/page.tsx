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
      if (active) setOptionsError(err instanceof ApiError ? `登录模式加载失败，已回退密钥登录：${err.message}` : '登录模式加载失败，已回退密钥登录。');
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
        if (!registrationEnabled) throw new ApiError('当前未开放注册。', 403);
        if (!USERNAME_PATTERN.test(username)) throw new ApiError('用户名需为 3–100 位小写 ASCII 字符，可包含数字、下划线和连字符。', 400);
        if (password.length < 12) throw new ApiError('密码至少需要 12 位。', 400);
        if (password !== passwordConfirmation) throw new ApiError('两次输入的密码不一致。', 400);
        if (!registrationKey.trim()) throw new ApiError('注册密钥不能为空。', 400);
        if (password === registrationKey) throw new ApiError('密码不能与注册密钥相同。', 400);
        await api.register(username, password, registrationKey);
      } else if (loginMode === 'account') {
        await api.login(username, password);
      } else {
        await api.enterWithKey(accessKey);
      }
      goToWorkspace();
    } catch (err) { setError(err instanceof ApiError ? err.message : formMode === 'register' ? '注册失败，请稍后重试。' : '登录失败，请稍后重试。'); }
    finally { setLoading(false); }
  }

  const isRegister = formMode === 'register';
  const introNote = loginMode === 'account' ? '内部工作台 · 账号登录' : '内部工作台 · 仅凭团队密钥进入';
  return <div className="login-screen"><section className="login-intro"><div className="brand"><span className="brand-mark"><Signal size={19} /></span><span><strong>{siteConfig.name}</strong><small>{siteConfig.tagline}</small></span></div><div className="login-copy"><p className="eyebrow">信号 / 工作台</p><h1>把信号，变成<br />值得发布的内容。</h1><p>从趋势发现、证据研究到分镜生产，一张桌面串起每一个编辑决策。所有分数都保留覆盖度，未知不会被伪装成确定。</p></div><p className="login-note">{introNote}</p></section><section className="login-form-wrap"><form className="login-form" onSubmit={submit}><p className="eyebrow">{isRegister ? '加入团队' : '欢迎回来'}</p><h1>{isRegister ? '注册工作台' : '登录工作台'}</h1><p className="lede">{isRegister ? '使用团队注册密钥创建账号。注册密钥不会被保存到浏览器。' : '登录后继续处理你的事件与内容项目。'}</p>{optionsError && <div className="login-note" role="status" aria-live="polite">{optionsError}</div>}{error && <div className="login-error" role="alert">{error}</div>}{isRegister ? <><div className="form-group"><label className="form-label" htmlFor="register-username">用户名</label><input id="register-username" className="text-input" type="text" autoComplete="username" required minLength={3} maxLength={100} pattern="[a-z0-9][a-z0-9_-]*" value={username} onChange={(event) => setUsername(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="register-password">密码</label><input id="register-password" className="text-input" type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="password-confirmation">确认密码</label><input id="password-confirmation" className="text-input" type="password" autoComplete="new-password" required minLength={12} value={passwordConfirmation} onChange={(event) => setPasswordConfirmation(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="registration-key">注册密钥</label><input id="registration-key" className="text-input" type="password" autoComplete="off" required value={registrationKey} onChange={(event) => setRegistrationKey(event.target.value)} /></div><Button type="submit" loading={loading}>创建账号</Button></> : loginMode === 'account' ? <><div className="form-group"><label className="form-label" htmlFor="username">用户名</label><input id="username" className="text-input" type="text" autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} /></div><div className="form-group"><label className="form-label" htmlFor="password">密码</label><input id="password" className="text-input" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></div><Button type="submit" loading={loading}>登录工作台</Button></> : <><div className="form-group"><label className="form-label" htmlFor="access-key">访问密钥</label><input id="access-key" className="text-input" type="password" autoComplete="current-password" required value={accessKey} onChange={(event) => setAccessKey(event.target.value)} /></div><Button type="submit" loading={loading}>进入工作台</Button></>}{registrationEnabled && <button type="button" className="button button-ghost" style={{ marginTop: 12, width: '100%' }} onClick={() => { setError(''); setFormMode(isRegister ? 'login' : 'register'); }}>{isRegister ? '返回登录' : '凭注册密钥创建账号'}</button>}</form></section></div>;
}
