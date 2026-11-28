import { useEffect, useRef } from 'react';

export function usePolling(callback: () => void, interval = 30000, enabled = true) {
  const saved = useRef(callback);
  useEffect(() => { saved.current = callback; }, [callback]);
  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => saved.current(), interval);
    return () => window.clearInterval(timer);
  }, [interval, enabled]);
}
