'use client';

import { FormEvent, useState } from 'react';
import { Signal } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { api, ApiError } from '@/lib/api';
import { Button } from '@/components/ui';

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setLoading(true);
    try {
      await api.enterWithKey(password);
      let target = '/radar';
      const next = new URLSearchParams(window.location.search).get('next');
      if (next?.startsWith('/') && !next.startsWith('//') && !/[\\\\\x00-\x20]/.test(next)) target = next;
      router.replace(target);
    }
    catch (err) { setError(err instanceof ApiError ? err.message : '登录失败，请稍后重试。'); }
    finally { setLoading(false); }
  }
  return <div className="login-screen"><section className="login-intro"><div className="brand"><span className="brand-mark"><Signal size={19} /></span><span><strong>SignalDesk</strong><small>编辑工作台</small></span></div><div className="login-copy"><p className="eyebrow">信号 / 工作台</p><h1>把信号，变成<br />值得发布的内容。</h1><p>从趋势发现、证据研究到分镜生产，一张桌面串起每一个编辑决策。所有分数都保留覆盖度，未知不会被伪装成确定。</p></div><p className="login-note">内部工作台 · 仅凭团队密钥进入</p></section><section className="login-form-wrap"><form className="login-form" onSubmit={submit}><p className="eyebrow">欢迎回来</p><h1>登录工作台</h1><p className="lede">登录后继续处理你的事件与内容项目。</p>{error && <div className="login-error" role="alert">{error}</div>}<div className="form-group"><label className="form-label" htmlFor="password">访问密钥</label><input id="password" className="text-input" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></div><Button type="submit" loading={loading}>进入工作台</Button></form></section></div>;
}
