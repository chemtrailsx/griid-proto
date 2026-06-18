import { cn } from '@/lib/utils';

interface BadgeProps {
  children: React.ReactNode;
  variant?: 'default' | 'success' | 'warning' | 'danger' | 'neutral';
  className?: string;
}

const variants = {
  default:  'bg-blue-900/40 text-blue-400 border border-blue-800',
  success:  'bg-green-900/40 text-green-400 border border-green-800',
  warning:  'bg-amber-900/40 text-amber-400 border border-amber-800',
  danger:   'bg-red-900/40 text-red-400 border border-red-800',
  neutral:  'bg-slate-700/60 text-slate-400 border border-slate-600',
};

export function Badge({ children, variant = 'default', className }: BadgeProps) {
  return (
    <span className={cn('inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium', variants[variant], className)}>
      {children}
    </span>
  );
}
