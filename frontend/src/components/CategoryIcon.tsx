import { ArrowLeftRight, HelpCircle, type LucideIcon } from 'lucide-react';
import type { Transaction } from '../types';
import { cn } from '../utils/format';
import { needsCategory } from '../utils/transactions';

const GREY = '#78847F';

interface CategoryIconProps {
  /** A category's emoji, or a line icon. */
  icon?: string | LucideIcon | null;
  color?: string | null;
  className?: string;
}

/** A round picture tinted with its color. Decorative: the name always stands beside it. */
export function CategoryIcon({ icon: Icon = HelpCircle, color, className }: CategoryIconProps) {
  const tint = color || GREY;
  return (
    <span aria-hidden="true" className={cn('inline-flex items-center justify-center w-[42px] h-[42px] flex-shrink-0 rounded-full text-lg leading-none', className)}
      style={{ color: tint, backgroundColor: `color-mix(in srgb, ${tint} 16%, transparent)` }}>
      {typeof Icon === 'string' ? Icon : Icon && <Icon className="w-5 h-5" />}
    </span>
  );
}

export function TransactionIcon({ txn }: { txn: Transaction }) {
  if (txn.type === 'transfer') return <CategoryIcon icon={ArrowLeftRight} />;
  if (needsCategory(txn)) return <CategoryIcon />;
  const from = txn.splits?.length ? txn.splits[0] : txn;
  return <CategoryIcon icon={from.category_icon || (from.category_name || txn.description || '?').charAt(0).toUpperCase()} color={from.category_color} />;
}
