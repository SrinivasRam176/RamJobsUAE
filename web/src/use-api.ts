import {useEffect, useState} from 'react';
import {api} from './lib';

export function useApi<T>(path: string | null, revision = 0) {
  const [state, set] = useState<{data?:T; error?:string; key?:string}>({});
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const key = `${path}:${revision}`;
    api<T>(path, {signal:controller.signal}).then(data => set({data,key})).catch(err => {
      if (!controller.signal.aborted) set({error:err.message,key});
    });
    return () => controller.abort();
  }, [path, revision]);
  return state.key === `${path}:${revision}` ? state : {};
}
