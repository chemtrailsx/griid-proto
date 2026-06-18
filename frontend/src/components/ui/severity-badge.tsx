import { cn } from '@/lib/utils';
import { SEVERITY_LABEL } from '@/types';

const colours: Record<number, string> = {
  1: 'bg-green-900/40 text-green-400 border-green-800',
  2: 'bg-green-900/40 text-green-400 border-green-800',
  3: 'bg-amber-900/40 text-amber-400 border-amber-800',
  4: 'bg-red-900/40 text-red-400 border-red-800',
  5: 'bg-red-950/60 text-red-300 border-red-700',
};

const dots: Record<number, string> = {
  1: 'bg-green-400', 2: 'bg-green-400',
  3: 'bg-amber-400', 4: 'bg-red-400', 5: 'bg-red-300',
};

export function SeverityBadge({ score }: { score: number | null }) {
  const s = score ?? 1;
  return (
    <span className={cn('inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-semibold border', colours[s])}>
      <span className={cn('w-1.5 h-1.5 rounded-full', dots[s])} />
      {SEVERITY_LABEL[s] ?? 'Unknown'}
    </span>
  );
}

export function SeverityDot({ score }: { score: number | null }) {
  const s = score ?? 1;
  return (
    <span className={cn('inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold text-white', {
      'bg-green-500': s <= 2,
      'bg-amber-500': s === 3,
      'bg-red-500': s === 4,
      'bg-red-700': s === 5,
    })}>
      {s}
    </span>
  );
}
