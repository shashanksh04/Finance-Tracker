import { useEffect, useState } from 'react';
import { authApi } from '../services/api';

/** Whether new accounts can be created; undefined until the server answers. */
export function useSignUpsOpen() {
  const [open, setOpen] = useState<boolean>();
  useEffect(() => { authApi.signUpsOpen().then(setOpen).catch(() => {}); }, []);
  return open;
}
