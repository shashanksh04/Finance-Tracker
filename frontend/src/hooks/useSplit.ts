import { useState } from 'react';
import { SplitShare } from '../types';
import { inputAmount } from '../utils/format';
import { resolveSplit, SplitRow } from '../utils/splits';

/** The split being edited in a form. `rows` is null while it has a single category. */
export function useSplit() {
  const [rows, setRows] = useState<SplitRow[] | null>(null);
  const [error, setError] = useState('');

  const change = (next: SplitRow[] | null) => { setRows(next); setError(''); };

  /** Start from a saved item's shares, or from no split. */
  const load = (splits?: SplitShare[]) =>
    change(splits?.length ? splits.map((s) => ({ ...s, category_id: s.category_id || '', amount: inputAmount(s.amount) })) : null);

  /** The shares to save (none without a split), or null after showing what is wrong. */
  const resolve = (total: number): SplitShare[] | null => {
    if (!rows) return [];
    const result = resolveSplit(rows, total);
    if ('shares' in result) return result.shares;
    setError(result.error);
    return null;
  };

  return { rows, error, change, load, resolve };
}

export type SplitState = ReturnType<typeof useSplit>;
