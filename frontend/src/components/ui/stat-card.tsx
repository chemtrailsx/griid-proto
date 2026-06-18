import { cn } from '@/lib/utils';

interface StatCardProps {
  label: string;
  value: string | number;
  sub?: string;
  icon?: string;
  trend?: 'up' | 'down' | 'neutral';
  trendValue?: string;
  accent?: 'blue' | 'red' | 'amber' | 'green' | 'purple';
}

const accents = {
  blue:   'text-blue-400',
  red:    'text-red-400',
  amber:  'text-amber-400',
  green:  'text-green-400',
  purple: 'text-purple-400',
};

export function StatCard({ label, value, sub, icon, trend, trendValue, accent = 'blue' }: StatCardProps) {
  return (
    <div className="bg-slate-800/50 border border-slate-700 rounded-xl p-5 flex flex-col gap-1">
      <div className="flex items-center justify-between">
        <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">{label}</p>
        {icon && <span className="text-lg opacity-60">{icon}</span>}
      </div>
      <p className={cn('text-3xl font-bold mt-1', accents[accent])}>{value}</p>
      <div className="flex items-center gap-2 mt-0.5">
        {sub && <p className="text-xs text-slate-500">{sub}</p>}
        {trend && trendValue && (
          <span className={cn('text-xs font-medium', trend === 'up' ? 'text-red-400' : trend === 'down' ? 'text-green-400' : 'text-slate-400')}>
            {trend === 'up' ? '↑' : trend === 'down' ? '↓' : '→'} {trendValue}
          </span>
        )}
      </div>
    </div>
  );
}
