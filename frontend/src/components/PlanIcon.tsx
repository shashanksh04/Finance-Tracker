import { ArrowLeftRight, Banknote, CreditCard, Droplet, FileText, Flame, Home, Repeat, Shield, Smartphone, Wifi, Zap, type LucideIcon } from 'lucide-react';
import type { UpcomingItem } from '../types';
import { CategoryIcon } from './CategoryIcon';

const KINDS: Record<UpcomingItem['kind'], [LucideIcon, string]> = {
  income: [Banknote, '#17B47E'], bill: [FileText, '#EFA22F'], expense: [Repeat, '#7A5AF5'],
  transfer: [ArrowLeftRight, '#78847F'], card: [CreditCard, '#E5569A'],
};
const NAMES: [RegExp, LucideIcon, string][] = [
  [/\b(rent|mortgage|hoa)\b/i, Home, '#7A5AF5'], [/\b(electric\w*|power|energy|utilit\w+)\b/i, Zap, '#EFA22F'],
  [/\b(internet|wi-?fi|broadband|cable)\b/i, Wifi, '#2B8CDE'], [/\b(phone|mobile|cell)\b/i, Smartphone, '#2B8CDE'],
  [/\binsurance\b/i, Shield, '#7A5AF5'], [/\bwater\b/i, Droplet, '#2B8CDE'], [/\bgas\b/i, Flame, '#EFA22F'],
];

/** The picture for a bill, paycheck or payment, picked from its name where it is a common one. */
export function PlanIcon({ kind, name }: Pick<UpcomingItem, 'kind' | 'name'>) {
  const known = (kind === 'bill' || kind === 'expense') && NAMES.find(([words]) => words.test(name));
  const [icon, color] = known ? [known[1], known[2]] : KINDS[kind];
  return <CategoryIcon icon={icon} color={color} />;
}
